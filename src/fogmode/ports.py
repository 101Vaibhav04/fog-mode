"""Ports: the only four things the application needs from infrastructure.

Local adapters live in `fogmode.adapters.local`. Cloud adapters (DynamoDB, EventBridge,
EventBridge Scheduler, SNS) are a later phase and must satisfy the same contracts
(see tests/test_contracts.py).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol


class Table(Protocol):
    """A DynamoDB-style single table: items keyed by (pk, sk), one GSI on (gsi1pk, gsi1sk)."""

    def put(self, item: dict[str, Any]) -> None: ...

    def put_if_absent(self, item: dict[str, Any]) -> bool: ...

    def get(self, pk: str, sk: str) -> dict[str, Any] | None: ...

    def query(
        self, pk: str, sk_prefix: str = "", *, reverse: bool = False, limit: int | None = None
    ) -> list[dict[str, Any]]: ...

    def query_index(
        self, gsi1pk: str, *, reverse: bool = False, limit: int | None = None
    ) -> list[dict[str, Any]]: ...

    def delete(self, pk: str, sk: str) -> None: ...


class EventBus(Protocol):
    def publish(self, detail_type: str, detail: dict[str, Any]) -> None: ...


class Scheduler(Protocol):
    """Periodically emits TripCheckDue for live trips until `until`."""

    def schedule_trip_checks(self, trip_id: str, until: datetime) -> None: ...

    def cancel_trip_checks(self, trip_id: str) -> None: ...


class Notifier(Protocol):
    def subscribe(self, trip_id: str, contact: str) -> None: ...

    def unsubscribe(self, trip_id: str) -> None: ...

    def send(
        self, trip_id: str, contact: str, subject: str, message: str, kind: str, sms: str = ""
    ) -> None: ...  # sms: the short text for phone numbers
