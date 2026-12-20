"""Security: private journeys, masked contacts, headers, CORS, input checks, host check and rate limits."""

import json
from datetime import timedelta

import pytest

from fogmode import service
from fogmode.handlers import api
from fogmode.timeutil import fmt_dt, now_ist

TRIP = {"from": "NDLS", "via": "LKO", "to": "GKP", "date": "2026-12-20", "leg1_train": "92411",
        "leg2_train": "93505", "mode": "demo", "scenario": "creeping_delay", "contact": "someone@example.com"}


def call(method, path, body=None, qs=None, headers=None):
    res = api.handler({"httpMethod": method, "path": path, "queryStringParameters": qs, "headers": headers or {},
                       "body": json.dumps(body) if body is not None else None})
    return res["statusCode"], (json.loads(res["body"]) if res["body"] not in (None, "null") else None), res["headers"]


def make_trip():
    status, view, _ = call("POST", "/api/trips", TRIP)
    assert status == 201
    return view["trip"]["trip_id"], view["owner_key"]


# ---- private journeys ------------------------------------------------------------------------------


def test_journey_needs_its_key(svc):
    trip_id, key = make_trip()
    assert len(trip_id) == 32 and len(key) >= 32  # neither guessable
    assert call("GET", f"/api/trips/{trip_id}")[0] == 404  # no key: looks like it doesn't exist
    assert call("GET", f"/api/trips/{trip_id}", headers={"X-Trip-Key": "wrong"})[0] == 404
    assert call("DELETE", f"/api/trips/{trip_id}", headers={"x-trip-key": "wrong"})[0] == 404
    assert call("POST", f"/api/trips/{trip_id}/sim", {"action": "run"})[0] == 404
    status, view, _ = call("GET", f"/api/trips/{trip_id}", headers={"X-Trip-Key": key})
    assert status == 200 and "owner_hash" not in view["trip"] and "owner_key" not in view["trip"]
    assert key not in json.dumps(view)


def test_listing_shows_only_your_journeys(svc):
    mine, key = make_trip()
    theirs, _ = make_trip()
    assert call("GET", "/api/trips")[1] == []
    listing = call("GET", "/api/trips", headers={"X-Trip-Keys": f"{mine}:{key},{theirs}:guess"})[1]
    assert [t["trip_id"] for t in listing] == [mine]


def test_contacts_are_masked_everywhere(svc):
    trip_id, key = make_trip()
    view = call("POST", f"/api/trips/{trip_id}/sim", {"action": "run"}, headers={"X-Trip-Key": key})[1]
    text = json.dumps(view)
    assert "someone@example.com" not in text
    assert view["trip"]["contact"] == "s***@example.com" and view["inbox"][0]["to"] == "s***@example.com"
    assert service.mask_contact("+91 98765 43210") == "******3210" and service.mask_contact("") == ""
    assert svc.repo.get_trip(trip_id).contact == "someone@example.com"  # still delivered to the real address


def test_journeys_from_before_keys_still_open(svc):
    trip_id, _ = make_trip()
    trip = svc.repo.get_trip(trip_id)
    trip.owner_hash = None  # as stored before this change
    svc.repo.save_trip_meta(trip)
    assert call("GET", f"/api/trips/{trip_id}")[0] == 200
    assert trip_id in [t["trip_id"] for t in call("GET", "/api/trips")[1]]


# ---- headers and CORS ------------------------------------------------------------------------------


def test_api_headers_and_cors(svc, monkeypatch):
    _, _, headers = call("GET", "/api/health", headers={"Origin": "https://evil.example"})
    assert headers["Cache-Control"] == "no-store" and headers["X-Content-Type-Options"] == "nosniff"
    assert "Access-Control-Allow-Origin" not in headers  # same-origin only by default
    monkeypatch.setenv("FOGMODE_ALLOWED_ORIGINS", "https://fogmode.example")
    status, _, headers = call("OPTIONS", "/api/trips", headers={"origin": "https://fogmode.example"})
    assert status == 204 and headers["Access-Control-Allow-Origin"] == "https://fogmode.example"
    assert "X-Trip-Key" in headers["Access-Control-Allow-Headers"]
    assert "Access-Control-Allow-Origin" not in call("GET", "/api/health", headers={"Origin": "https://x.example"})[2]


# ---- input checks ----------------------------------------------------------------------------------


@pytest.mark.parametrize("qs", [
    {"from": "NDLS/../x", "via": "LKO", "date": "2026-12-20"},
    {"from": "NDLS", "via": "LKO?x=1", "date": "2026-12-20"},
    {"from": "NDLS", "via": "L" * 7, "date": "2026-12-20"},
])
def test_station_codes_are_checked(svc, qs):
    status, body, _ = call("GET", "/api/trains", qs=qs)
    assert status == 400 and "station code" in body["error"]


def test_trip_fields_are_checked(svc):
    for patch, msg in (({"leg1_train": "1/2"}, "train number"), ({"to": "<script>"}, "station code"),
                       ({"contact": "a@b.co" + "x" * 100}, "contact"), ({"leg2_date": "tomorrow"}, "YYYY-MM-DD")):
        status, body, _ = call("POST", "/api/trips", {**TRIP, **patch})
        assert status == 400 and msg in body["error"], patch


def test_status_reports_are_checked(svc):
    day = now_ist().date().isoformat()
    ok = {"train_no": "92411", "date": day, "delay_min": 30}
    assert call("POST", "/api/status", ok)[0] == 202
    for patch, msg in (({"train_no": "92411#x"}, "train number"), ({"station": "LKO/x"}, "station code"),
                       ({"reported_at": fmt_dt(now_ist() + timedelta(hours=3))}, "last 2 days"),
                       ({"reported_at": fmt_dt(now_ist() - timedelta(days=5))}, "last 2 days"),
                       ({"reported_at": "yesterday"}, "ISO")):
        status, body, _ = call("POST", "/api/status", {**ok, **patch})
        assert status == 400 and msg in body["error"], patch


def test_size_limits(svc):
    assert call("POST", "/api/trips", {**TRIP, "pad": "x" * 20000})[0] == 413
    assert call("GET", "/api/stations", qs={"q": "x" * 101})[0] == 400


def test_railradar_urls_cannot_be_reshaped(monkeypatch):
    from fogmode.railradar import RailRadar

    seen = []
    rr = RailRadar("k", table=None)  # type: ignore[arg-type]
    monkeypatch.setattr(rr, "get", lambda kind, path, params=None: seen.append(path) or {"data": []})
    rr.between("NDLS/../x", "LKO", "2026-12-20")
    rr.schedule("123/456")
    assert seen == ["/trains/between/NDLS%2F..%2Fx/LKO", "/trains/123%2F456"]


# ---- the web server ---------------------------------------------------------------------------------


@pytest.fixture
def client(svc):
    from fastapi.testclient import TestClient

    from fogmode import devserver

    devserver._hits.clear()
    with TestClient(devserver.app) as c:
        yield c
    devserver._hits.clear()


def test_web_server_headers_and_no_docs(client):
    page = client.get("/")
    assert page.status_code == 200
    csp = page.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert page.headers["x-frame-options"] == "DENY" and page.headers["referrer-policy"] == "no-referrer"
    assert "clipboard-read=()" in page.headers["permissions-policy"]
    assert "server" not in page.headers
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_web_server_rejects_unknown_hosts(client):
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400


def test_web_server_rate_limit(client, monkeypatch):
    from fogmode import devserver

    monkeypatch.setitem(devserver.RATE_LIMITS, "read", 3)
    assert [client.get("/api/health").status_code for _ in range(4)] == [200, 200, 200, 429]
    blocked = client.get("/api/health")
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) >= 1
    assert client.get("/").status_code == 200  # the page itself is not limited
