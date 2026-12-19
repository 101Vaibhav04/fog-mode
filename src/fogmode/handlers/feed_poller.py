"""Scheduled (every few minutes): fetch real running status from RailRadar for trips in progress.

In the cloud this is an EventBridge Scheduler rule -> this Lambda. Does nothing unless a key is set.
"""

from __future__ import annotations

from typing import Any

from .. import service
from ..config import get_services


def handler(event: dict[str, Any] | None = None, context: Any = None) -> dict[str, Any]:
    return service.poll_real_trains(get_services())
