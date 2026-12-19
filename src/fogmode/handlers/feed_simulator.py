"""Demo train feed: replays a scenario for one demo trip and emits TrainStatusUpdated events.

event: {"action": "step" | "run" | "reset", "trip_id": "...", "steps": 1, "scenario": "..."}
"""

from __future__ import annotations

from typing import Any

from .. import service
from ..config import get_services


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    svc = get_services()
    action = event.get("action", "step")
    trip_id = event["trip_id"]
    if action == "reset":
        return service.sim_reset(svc, trip_id, event.get("scenario"))
    if action == "run":
        return service.sim_run(svc, trip_id)
    if action == "step":
        return service.sim_step(svc, trip_id, int(event.get("steps") or 1))
    raise service.ServiceError(f"Unknown simulator action '{action}'")
