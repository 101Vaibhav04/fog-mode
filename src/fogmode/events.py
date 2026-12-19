"""Event names and the EventBridge-shaped envelope used everywhere (locally and, later, on AWS)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

SOURCE = "fogmode"

TRAIN_STATUS_UPDATED = "TrainStatusUpdated"  # detail: feed_key, observed_at, delay_min, ...
TRIP_CHECK_DUE = "TripCheckDue"  # detail: trip_id, now
CONNECTION_RISK_CHANGED = "ConnectionRiskChanged"  # detail: trip_id, kind, subject, message, ...


def make_event(detail_type: str, detail: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": "0",
        "id": str(uuid.uuid4()),
        "source": SOURCE,
        "detail-type": detail_type,
        "time": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "detail": detail,
    }
