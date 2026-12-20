"""Triggered by TrainStatusUpdated (fan out to every trip on that train) or TripCheckDue."""

from __future__ import annotations

from typing import Any

from .. import service
from ..config import get_services
from ..events import TRAIN_STATUS_UPDATED, TRIP_CHECK_DUE
from ..timeutil import now_ist, parse_dt


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    svc = get_services()
    detail = event.get("detail") or {}
    kind = event.get("detail-type")
    if kind == TRAIN_STATUS_UPDATED:
        now = parse_dt(detail["observed_at"])
        trip_ids = svc.repo.trip_ids_for_feed(detail["feed_key"])
    elif kind == TRIP_CHECK_DUE:
        # EventBridge Scheduler sends no time: the check is for "now".
        now = parse_dt(detail["now"]) if detail.get("now") else now_ist()
        trip_ids = [detail["trip_id"]]
    else:
        return {"evaluated": 0, "ignored": kind}

    results = []
    for trip_id in trip_ids:
        ev = service.evaluate_trip(svc, trip_id, now)
        if ev:
            results.append({"trip_id": trip_id, "state": ev.state, "alert": ev.alert_kind})
    return {"evaluated": len(results), "results": results}
