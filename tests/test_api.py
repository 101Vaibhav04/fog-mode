"""API handler tests (Lambda proxy events) plus a smoke test through the local dev server."""

import json
import re
from datetime import timedelta

import pytest

from fogmode.handlers import api
from fogmode.timeutil import now_ist

TRIP = {"from": "NDLS", "via": "LKO", "to": "GKP", "date": "2026-12-20", "leg1_train": "92411",
        "leg2_train": "93505", "mode": "demo", "scenario": "creeping_delay", "contact": "me@example.com"}


KEYS: dict[str, str] = {}  # journey id -> owner key, as the browser keeps them


def call(method, path, body=None, qs=None, headers=None):
    m = re.match(r"^/api/trips/([A-Za-z0-9]+)", path)
    sent = {"X-Trip-Keys": ",".join(f"{k}:{v}" for k, v in KEYS.items())}
    if m and m.group(1) in KEYS:
        sent["X-Trip-Key"] = KEYS[m.group(1)]
    res = api.handler({"httpMethod": method, "path": path, "queryStringParameters": qs,
                       "body": json.dumps(body) if body is not None else None, "headers": {**sent, **(headers or {})}})
    data = json.loads(res["body"]) if res["body"] not in (None, "null") else None
    if method == "POST" and path == "/api/trips" and res["statusCode"] == 201:
        KEYS[data["trip"]["trip_id"]] = data["owner_key"]
    return res["statusCode"], data


@pytest.fixture(autouse=True)
def _fresh_keys():
    KEYS.clear()


def test_catalog_and_options(svc):
    status, cat = call("GET", "/api/catalog")
    assert status == 200 and len(cat["corridors"]) == 2 and len(cat["scenarios"]) == 6
    status, trains = call("GET", "/api/trains", qs={"from": "NDLS", "via": "LKO", "date": "2026-12-20"})
    assert status == 200 and "92411" in [t["train_no"] for t in trains]
    status, conns = call("GET", "/api/connections", qs={"from": "NDLS", "via": "LKO", "to": "GKP",
                                                         "date": "2026-12-20", "leg1_train": "92411"})
    assert status == 200 and conns[0]["gap_min"] == 25


def test_demo_trip_lifecycle(svc):
    status, view = call("POST", "/api/trips", TRIP)
    assert status == 201
    trip_id = view["trip"]["trip_id"]
    assert view["latest"]["state"] == "ON_TRACK"
    assert view["sim"]["t"] == -180 and len(view["observations"]) == 1  # report at t=-180 backfilled

    status, view = call("POST", f"/api/trips/{trip_id}/sim", {"action": "step", "steps": 3})
    assert status == 200 and view["sim"]["t"] == -150

    status, view = call("POST", f"/api/trips/{trip_id}/sim", {"action": "run"})
    assert view["sim"]["done"] and view["trip"]["state"] == "MISSED"
    assert [m["to"] for m in view["inbox"]] == ["m***@example.com"] * 3  # masked in the API

    status, view = call("POST", f"/api/trips/{trip_id}/sim", {"action": "reset", "scenario": "on_time"})
    assert view["trip"]["state"] == "ON_TRACK" and view["alerts"] == [] and view["inbox"] == []
    assert view["trip"]["scenario"] == "on_time"

    status, listing = call("GET", "/api/trips")
    assert [t["trip_id"] for t in listing] == [trip_id]

    assert call("DELETE", f"/api/trips/{trip_id}")[0] == 200
    assert call("GET", f"/api/trips/{trip_id}")[0] == 404
    assert svc.repo.observations(f"92411#2026-12-20#SIM#{trip_id}") == []


@pytest.mark.parametrize("patch,msg", [
    ({"leg2_train": "93501"}, "not a feasible connection"),  # 04:30 leaves before 06:20 arrival
    ({"leg1_train": "99999"}, "does not run"),
    ({"scenario": "nope"}, "Unknown scenario"),
    ({"contact": "not an email"}, "contact"),
    ({"date": "20-12-2026"}, "YYYY-MM-DD"),
    ({"mobility": "rocket"}, "mobility"),
])
def test_validation_errors(svc, patch, msg):
    status, body = call("POST", "/api/trips", {**TRIP, **patch})
    assert status == 400 and msg in body["error"]


def test_routing_errors(svc):
    assert call("GET", "/api/nope")[0] == 404
    assert call("PUT", "/api/trips")[0] == 405
    res = api.handler({"httpMethod": "POST", "path": "/api/trips", "body": "{not json"})
    assert res["statusCode"] == 400


def test_live_trip_status_fan_out(svc):
    today = now_ist().date()
    # Pick a live trip whose connection is still in the future: tomorrow night's train.
    day = (today + timedelta(days=1)).isoformat()
    status, view = call("POST", "/api/trips", {**TRIP, "mode": "live", "date": day, "scenario": None})
    assert status == 201
    trip_id = view["trip"]["trip_id"]
    assert trip_id in svc.scheduler.active()

    status, res = call("POST", "/api/status", {"train_no": "92411", "date": day, "delay_min": 95,
                                               "source": "manual report"})
    assert status == 202 and res["affected_trips"] == [trip_id]
    status, view = call("GET", f"/api/trips/{trip_id}")
    assert view["observations"][0]["delay_min"] == 95
    assert call("POST", "/api/status", {"train_no": "92411", "date": day})[0] == 400


def test_live_trip_rejects_departed_connection(svc):
    status, body = call("POST", "/api/trips", {**TRIP, "mode": "live", "date": "2020-01-01"})
    assert status == 400 and "already departed" in body["error"]


def test_dev_server_smoke(svc, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from fogmode import devserver

    with TestClient(devserver.app) as client:
        assert client.get("/api/health").json() == {"ok": True}
        assert client.post("/api/trips", json=TRIP).status_code == 201
        page = client.get("/")
        assert page.status_code == 200 and "Fog Mode" in page.text
        manifest = client.get("/manifest.webmanifest")
        assert manifest.status_code == 200 and manifest.headers["content-type"].startswith("application/manifest+json")
        assert manifest.json()["short_name"] == "Fog Mode"
        sw = client.get("/sw.js")
        assert sw.status_code == 200 and sw.headers["content-type"].startswith("text/javascript")
        assert client.get("/icon-512.png").content[:4] == b"\x89PNG"
        assert "share.js" in client.get("/share.html").text


def test_share_link_is_read_only_and_can_be_turned_off(svc):
    status, view = call("POST", "/api/trips", TRIP)
    trip_id = view["trip"]["trip_id"]
    status, shared = call("POST", f"/api/trips/{trip_id}/share")
    token = shared["token"]
    assert status == 200 and shared["path"] == f"share.html#{token}" and shared["trip"]["share_token"] == token
    assert call("POST", f"/api/trips/{trip_id}/share")[1]["token"] == token  # same link when asked again

    status, public = call("GET", f"/api/share/{token}")
    assert status == 200 and public["legs"][1]["train_no"] == "93505"
    text = json.dumps(public)
    assert "me@example.com" not in text and trip_id not in text and "inbox" not in public

    assert call("DELETE", f"/api/trips/{trip_id}/share")[0] == 200
    assert call("GET", f"/api/share/{token}")[0] == 404
    assert call("GET", "/api/share/not-a-real-token")[0] == 404

    token2 = call("POST", f"/api/trips/{trip_id}/share")[1]["token"]
    assert token2 != token
    call("DELETE", f"/api/trips/{trip_id}")
    assert call("GET", f"/api/share/{token2}")[0] == 404
