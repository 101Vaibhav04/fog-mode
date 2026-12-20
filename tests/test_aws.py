"""The app wired to the AWS adapters (FOGMODE_ENV=aws), against moto's DynamoDB, EventBridge and Scheduler."""

import json
from datetime import timedelta
from decimal import Decimal

import pytest

pytest.importorskip("moto")

from aws_fakes import GROUP, fake_aws, make_aws_env  # noqa: E402
from fogmode.adapters.aws import _from_dynamo, _to_dynamo  # noqa: E402
from fogmode.config import build_aws, set_services  # noqa: E402
from fogmode.handlers import api, risk_evaluator  # noqa: E402
from fogmode.timeutil import now_ist  # noqa: E402

TRIP = {"from": "NDLS", "via": "LKO", "to": "GKP", "date": "2026-12-20", "leg1_train": "92411",
        "leg2_train": "93505", "mode": "demo", "scenario": "creeping_delay", "contact": "me@example.com"}


@pytest.fixture
def aws_svc(monkeypatch):
    with fake_aws(monkeypatch):
        make_aws_env(monkeypatch)
        svc = build_aws()
        sent: list[dict] = []
        real_put = svc.bus._client.put_events
        monkeypatch.setattr(svc.bus._client, "put_events", lambda **kw: (sent.extend(kw["Entries"]),
                                                                           real_put(**kw))[1])
        svc.sent_events = sent
        set_services(svc)
        yield svc
        set_services(None)


def call(method, path, body=None, key=None):
    headers = {"X-Trip-Key": key} if key else {}
    res = api.handler({"httpMethod": method, "path": path, "headers": headers,
                       "body": json.dumps(body) if body is not None else None})
    return res["statusCode"], json.loads(res["body"])


def test_numbers_survive_dynamodb():
    item = {"f": 2.5, "whole_float": 5.0, "i": 7, "b": True, "n": None, "nested": [{"x": 0.1}]}
    stored = _to_dynamo(item)
    assert stored["f"] == Decimal("2.5") and stored["b"] is True
    back = _from_dynamo(stored)
    assert back == item and isinstance(back["whole_float"], float) and isinstance(back["i"], int)


def test_demo_journey_runs_in_process(aws_svc):
    status, view = call("POST", "/api/trips", TRIP)
    assert status == 201
    trip_id, key = view["trip"]["trip_id"], view["owner_key"]
    status, view = call("POST", f"/api/trips/{trip_id}/sim", {"action": "run"}, key)
    assert status == 200 and view["sim"]["done"] and view["trip"]["state"] == "MISSED"
    assert [m["to"] for m in view["inbox"]] == ["m***@example.com"] * 3
    assert aws_svc.sent_events == []  # a demo night never goes through EventBridge
    assert aws_svc.repo.get_trip(trip_id).owner_hash  # stored in DynamoDB, key itself is not


def test_live_journey_uses_eventbridge_and_a_schedule(aws_svc):
    import boto3

    day = (now_ist().date() + timedelta(days=1)).isoformat()
    status, view = call("POST", "/api/trips", {**TRIP, "mode": "live", "date": day, "scenario": None})
    assert status == 201
    trip_id, key = view["trip"]["trip_id"], view["owner_key"]

    assert [e["DetailType"] for e in aws_svc.sent_events] == ["TripCheckDue"]
    schedule = boto3.client("scheduler").get_schedule(Name=f"trip-{trip_id}", GroupName=GROUP)
    assert schedule["ScheduleExpression"] == "rate(5 minutes)"
    assert json.loads(schedule["Target"]["Input"]) == {"trip_id": trip_id}

    # What the EventBridge rule hands the evaluator Lambda when the schedule fires (no "now" in it).
    result = risk_evaluator.handler({"detail-type": "TripCheckDue", "detail": {"trip_id": trip_id}})
    assert result["evaluated"] == 1

    status, _ = call("DELETE", f"/api/trips/{trip_id}", key=key)
    assert status == 200
    with pytest.raises(boto3.client("scheduler").exceptions.ResourceNotFoundException):
        boto3.client("scheduler").get_schedule(Name=f"trip-{trip_id}", GroupName=GROUP)


def test_web_lambda_serves_the_app_with_headers(monkeypatch):
    import base64
    import gzip
    from pathlib import Path

    from fogmode.handlers import web

    monkeypatch.setenv("FOGMODE_WEB_DIR", str(Path(__file__).resolve().parents[1] / "web"))
    monkeypatch.setattr(web, "_files", None)
    res = web.handler({"httpMethod": "GET", "path": "/", "headers": {"Accept-Encoding": "gzip, br"}})
    assert res["statusCode"] == 200 and res["headers"]["Content-Encoding"] == "gzip"
    assert b"<html" in gzip.decompress(base64.b64decode(res["body"])).lower()
    h = res["headers"]
    assert "script-src 'self'" in h["Content-Security-Policy"] and h["X-Frame-Options"] == "DENY"
    assert h["Strict-Transport-Security"].startswith("max-age=")
    js = web.handler({"httpMethod": "GET", "path": "/app.js", "headers": {}})
    assert js["headers"]["Content-Type"].startswith("text/javascript")
    again = web.handler({"httpMethod": "GET", "path": "/app.js", "headers": {"If-None-Match": js["headers"]["ETag"]}})
    assert again["statusCode"] == 304
    for path in ("/../pyproject.toml", "/nope.js", "/%2e%2e/.env"):
        assert web.handler({"httpMethod": "GET", "path": path, "headers": {}})["statusCode"] == 404
    assert web.handler({"httpMethod": "POST", "path": "/", "headers": {}})["statusCode"] == 405
