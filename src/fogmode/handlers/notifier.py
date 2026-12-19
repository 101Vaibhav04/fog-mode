"""Triggered by ConnectionRiskChanged: deliver the alert through the Notifier port."""

from __future__ import annotations

from typing import Any

from ..config import get_services


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    svc = get_services()
    d = event.get("detail") or {}
    trip = svc.repo.get_trip(d["trip_id"])
    if not trip:
        return {"sent": False, "reason": "trip deleted"}
    svc.notifier.send(trip.trip_id, trip.contact, d["subject"], d["message"], d["kind"], d.get("sms", ""))
    return {"sent": True}
