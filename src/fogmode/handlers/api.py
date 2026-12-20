"""HTTP API as one Lambda-proxy-style handler (API Gateway REST or HTTP API event shapes).

Routes (all JSON):
  GET    /api/health
  GET    /api/catalog
  GET    /api/trains?from=&via=&date=                     leg 1 options
  GET    /api/connections?from=&via=&to=&date=&leg1_train= leg 2 options
  GET    /api/check?from=&via=&to=&date=&leg1_train=&mobility=  how often each connection fails in fog
  GET    /api/fog                  tonight's fog forecast at every station
  GET    /api/stations?q=          find any Indian station by code or name (en/hi)
  GET    /api/stations/{code}      station guide: help, change times, trains
  GET    /api/trips[?mode=demo|live]
  POST   /api/trips
  GET    /api/trips/{id}
  DELETE /api/trips/{id}
  POST   /api/trips/{id}/sim       {"action": "step"|"run"|"reset", "steps": n, "scenario": ".."}
  POST   /api/trips/{id}/settings  {"sleep": true|false}
  POST   /api/trips/{id}/switch    {"train_no": "..", "date": "YYYY-MM-DD"}  move to a later connection
  POST   /api/trips/{id}/made-it   {"transfer_min": n}  the traveller caught the connection
  POST   /api/trips/{id}/outcome   {"made_it": true|false}  answer to "did you make it?"
  GET    /api/outcomes[?mode=live|demo]  how the percentages did on travellers' answers
  POST   /api/trips/{id}/share     create (or return) a read-only share link
  DELETE /api/trips/{id}/share     turn the share link off
  GET    /api/share/{token}        what the share link shows (no contact details)
  POST   /api/status               live running-status report (feed adapter / manual)
  GET    /api/scoreboard[?nights=]  Fog Mode vs a naive alerter, plus calibration
  GET    /api/railradar            real-train data: on/off and this month's request budget
  GET    /api/cost                 estimated AWS cost of watching one journey
  (GET /api/trains and /api/connections take &source=railradar for real trains)
"""

from __future__ import annotations

import base64
import json
import logging
import re
from collections.abc import Callable
from typing import Any

from .. import service
from ..config import get_services
from . import feed_simulator

log = logging.getLogger("fogmode.api")

Route = tuple[str, re.Pattern[str], Callable[..., tuple[int, Any]]]


def _health(svc, params, qs, body):
    return 200, {"ok": True}


def _catalog(svc, params, qs, body):
    return 200, service.catalog(svc)


def _trains(svc, params, qs, body):
    _need(qs, "from", "via", "date")
    return 200, service.leg1_options(svc, qs["from"], qs["via"], qs["date"], qs.get("source"))


def _connections(svc, params, qs, body):
    _need(qs, "from", "via", "to", "date", "leg1_train")
    return 200, service.leg2_options(svc, qs["from"], qs["via"], qs["to"], qs["date"], qs["leg1_train"],
                                     qs.get("source"))


def _check(svc, params, qs, body):
    _need(qs, "from", "via", "to", "date", "leg1_train")
    return 200, service.check_connection(svc, qs["from"], qs["via"], qs["to"], qs["date"], qs["leg1_train"],
                                         qs.get("mobility") or "normal", qs.get("source"))


def _fog(svc, params, qs, body):
    return 200, service.fog_tonight(svc)


def _station_search(svc, params, qs, body):
    return 200, service.station_search(qs.get("q") or "")


def _station(svc, params, qs, body):
    return 200, service.station_view(svc, params["code"])


def _list_trips(svc, params, qs, body):
    return 200, service.list_trips(svc, qs.get("mode"))


def _create_trip(svc, params, qs, body):
    trip = service.create_trip(svc, body)
    return 201, service.trip_view(svc, trip.trip_id)


def _get_trip(svc, params, qs, body):
    return 200, service.trip_view(svc, params["trip_id"])


def _delete_trip(svc, params, qs, body):
    service.delete_trip(svc, params["trip_id"])
    return 200, {"deleted": params["trip_id"]}


def _sim(svc, params, qs, body):
    sim = feed_simulator.handler({**body, "trip_id": params["trip_id"]}, None)
    return 200, {"sim": sim, **service.trip_view(svc, params["trip_id"])}


def _settings(svc, params, qs, body):
    service.update_settings(svc, params["trip_id"], body)
    return 200, service.trip_view(svc, params["trip_id"])


def _switch(svc, params, qs, body):
    service.switch_connection(svc, params["trip_id"], body)
    return 200, service.trip_view(svc, params["trip_id"])


def _made_it(svc, params, qs, body):
    service.made_it(svc, params["trip_id"], body)
    return 200, service.trip_view(svc, params["trip_id"])


def _outcome(svc, params, qs, body):
    service.report_outcome(svc, params["trip_id"], body)
    return 200, service.trip_view(svc, params["trip_id"])


def _outcomes(svc, params, qs, body):
    mode = qs.get("mode") or "live"
    if mode not in ("live", "demo"):
        raise service.ServiceError("mode must be live or demo")
    return 200, service.outcome_stats(svc, mode)


def _share(svc, params, qs, body):
    token = service.create_share(svc, params["trip_id"])
    return 200, {"token": token, "path": f"share.html#{token}", **service.trip_view(svc, params["trip_id"])}


def _unshare(svc, params, qs, body):
    service.revoke_share(svc, params["trip_id"])
    return 200, {"shared": False}


def _shared(svc, params, qs, body):
    return 200, service.shared_view(svc, params["token"])


def _railradar(svc, params, qs, body):
    from ..railradar import status

    return 200, status(svc.railradar)


def _cost(svc, params, qs, body):
    from ..cost import estimate

    return 200, estimate()


def _scoreboard(svc, params, qs, body):
    from ..evaluation import cached_scoreboard

    nights = min(1000, max(50, int(qs.get("nights") or 400)))
    return 200, cached_scoreboard(nights, int(qs.get("seed") or 7))


def _status(svc, params, qs, body):
    return 202, service.ingest_status(svc, body)


ROUTES: list[Route] = [
    ("GET", re.compile(r"^/api/health$"), _health),
    ("GET", re.compile(r"^/api/catalog$"), _catalog),
    ("GET", re.compile(r"^/api/trains$"), _trains),
    ("GET", re.compile(r"^/api/connections$"), _connections),
    ("GET", re.compile(r"^/api/check$"), _check),
    ("GET", re.compile(r"^/api/fog$"), _fog),
    ("GET", re.compile(r"^/api/stations$"), _station_search),
    ("GET", re.compile(r"^/api/stations/(?P<code>[A-Za-z]{1,6})$"), _station),
    ("GET", re.compile(r"^/api/trips$"), _list_trips),
    ("POST", re.compile(r"^/api/trips$"), _create_trip),
    ("GET", re.compile(r"^/api/trips/(?P<trip_id>[A-Za-z0-9]+)$"), _get_trip),
    ("DELETE", re.compile(r"^/api/trips/(?P<trip_id>[A-Za-z0-9]+)$"), _delete_trip),
    ("POST", re.compile(r"^/api/trips/(?P<trip_id>[A-Za-z0-9]+)/sim$"), _sim),
    ("POST", re.compile(r"^/api/trips/(?P<trip_id>[A-Za-z0-9]+)/settings$"), _settings),
    ("POST", re.compile(r"^/api/trips/(?P<trip_id>[A-Za-z0-9]+)/switch$"), _switch),
    ("POST", re.compile(r"^/api/trips/(?P<trip_id>[A-Za-z0-9]+)/made-it$"), _made_it),
    ("POST", re.compile(r"^/api/trips/(?P<trip_id>[A-Za-z0-9]+)/outcome$"), _outcome),
    ("GET", re.compile(r"^/api/outcomes$"), _outcomes),
    ("POST", re.compile(r"^/api/trips/(?P<trip_id>[A-Za-z0-9]+)/share$"), _share),
    ("DELETE", re.compile(r"^/api/trips/(?P<trip_id>[A-Za-z0-9]+)/share$"), _unshare),
    ("GET", re.compile(r"^/api/share/(?P<token>[A-Za-z0-9_-]{8,40})$"), _shared),
    ("POST", re.compile(r"^/api/status$"), _status),
    ("GET", re.compile(r"^/api/scoreboard$"), _scoreboard),
    ("GET", re.compile(r"^/api/railradar$"), _railradar),
    ("GET", re.compile(r"^/api/cost$"), _cost),
]


def _need(qs: dict[str, str], *keys: str) -> None:
    missing = [k for k in keys if not qs.get(k)]
    if missing:
        raise service.ServiceError(f"Missing query parameters: {', '.join(missing)}")


def _response(status: int, payload: Any) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Allow-Methods": "GET,POST,DELETE,OPTIONS",
        },
        "body": json.dumps(payload, default=str),
    }


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    method = (event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method") or "GET")
    method = method.upper()
    path = event.get("path") or event.get("rawPath") or "/"
    if method == "OPTIONS":
        return _response(204, None)
    qs = {k: v for k, v in (event.get("queryStringParameters") or {}).items() if v is not None}

    raw = event.get("body")
    try:
        if raw and event.get("isBase64Encoded"):
            raw = base64.b64decode(raw).decode("utf-8")
        body = json.loads(raw) if raw else {}
        if not isinstance(body, dict):
            raise ValueError
    except ValueError:
        return _response(400, {"error": "Body must be a JSON object"})

    path_matched = False
    for route_method, pattern, fn in ROUTES:
        m = pattern.match(path)
        if not m:
            continue
        path_matched = True
        if route_method != method:
            continue
        try:
            status, payload = fn(get_services(), m.groupdict(), qs, body)
            return _response(status, payload)
        except service.ServiceError as e:
            return _response(e.status, {"error": str(e)})
        except Exception:
            log.exception("Unhandled error on %s %s", method, path)
            return _response(500, {"error": "Internal error"})
    if path_matched:
        return _response(405, {"error": f"{method} not allowed on {path}"})
    return _response(404, {"error": f"No route for {path}"})
