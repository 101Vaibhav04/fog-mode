"""Local stand-ins for the cloud services: a JSON-backed table, an in-process event bus,
a ticker scheduler and an inbox notifier."""

from __future__ import annotations

import copy
import json
import logging
import os
import threading
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from ..events import TRIP_CHECK_DUE, make_event
from ..timeutil import fmt_dt, now_ist

log = logging.getLogger("fogmode.local")

Handler = Callable[[dict[str, Any], Any], Any]


class LocalTable:
    """In-memory single table with optional JSON persistence (mirrors the DynamoDB layout)."""

    def __init__(self, path: str | Path | None = None):
        self._path = Path(path) if path else None
        self._items: dict[tuple[str, str], dict[str, Any]] = {}
        self._lock = threading.RLock()
        if self._path and self._path.exists():
            data = json.loads(self._path.read_text(encoding="utf-8"))
            self._items = {(i["pk"], i["sk"]): i for i in data}

    def _save(self) -> None:
        if not self._path:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(list(self._items.values())), encoding="utf-8")
        os.replace(tmp, self._path)

    def put(self, item: dict[str, Any]) -> None:
        with self._lock:
            self._items[(item["pk"], item["sk"])] = copy.deepcopy(item)
            self._save()

    def put_if_absent(self, item: dict[str, Any]) -> bool:
        with self._lock:
            key = (item["pk"], item["sk"])
            if key in self._items:
                return False
            self._items[key] = copy.deepcopy(item)
            self._save()
            return True

    def get(self, pk: str, sk: str) -> dict[str, Any] | None:
        with self._lock:
            item = self._items.get((pk, sk))
            return copy.deepcopy(item) if item else None

    def query(
        self, pk: str, sk_prefix: str = "", *, reverse: bool = False, limit: int | None = None
    ) -> list[dict[str, Any]]:
        with self._lock:
            items = [
                copy.deepcopy(v) for (p, s), v in self._items.items() if p == pk and s.startswith(sk_prefix)
            ]
        items.sort(key=lambda i: i["sk"], reverse=reverse)
        return items[:limit] if limit else items

    def query_index(
        self, gsi1pk: str, *, reverse: bool = False, limit: int | None = None
    ) -> list[dict[str, Any]]:
        with self._lock:
            items = [copy.deepcopy(v) for v in self._items.values() if v.get("gsi1pk") == gsi1pk]
        items.sort(key=lambda i: str(i.get("gsi1sk", "")), reverse=reverse)
        return items[:limit] if limit else items

    def delete(self, pk: str, sk: str) -> None:
        with self._lock:
            if self._items.pop((pk, sk), None) is not None:
                self._save()


class LocalEventBus:
    """Delivers EventBridge-shaped events to subscribed handlers, in order, one at a time.

    Events published while a handler runs are queued and delivered after it, like a real bus.
    """

    def __init__(self, raise_errors: bool = False):
        self._routes: dict[str, list[Handler]] = defaultdict(list)
        self._queue: deque[dict[str, Any]] = deque()
        self._lock = threading.RLock()
        self._dispatching = False
        self.raise_errors = raise_errors
        self.history: deque[dict[str, Any]] = deque(maxlen=500)

    def subscribe(self, detail_type: str, handler: Handler) -> None:
        self._routes[detail_type].append(handler)

    def publish(self, detail_type: str, detail: dict[str, Any]) -> None:
        event = make_event(detail_type, detail)
        with self._lock:
            self._queue.append(event)
            self.history.append(event)
            if self._dispatching:
                return
            self._dispatching = True
            try:
                while self._queue:
                    ev = self._queue.popleft()
                    for handler in self._routes.get(ev["detail-type"], []):
                        try:
                            handler(ev, None)
                        except Exception:
                            log.exception("handler failed for %s", ev["detail-type"])
                            if self.raise_errors:
                                self._queue.clear()
                                raise
            finally:
                self._dispatching = False


class LocalScheduler:
    """Keeps a list of live trips; `tick(now)` emits TripCheckDue for each (the dev server calls it)."""

    def __init__(self, bus: LocalEventBus):
        self._bus = bus
        self._until: dict[str, datetime] = {}
        self._lock = threading.Lock()

    def schedule_trip_checks(self, trip_id: str, until: datetime) -> None:
        with self._lock:
            self._until[trip_id] = until

    def cancel_trip_checks(self, trip_id: str) -> None:
        with self._lock:
            self._until.pop(trip_id, None)

    def active(self) -> dict[str, datetime]:
        with self._lock:
            return dict(self._until)

    def tick(self, now: datetime | None = None) -> int:
        now = now or now_ist()
        due = []
        with self._lock:
            for trip_id, until in list(self._until.items()):
                if now > until:
                    del self._until[trip_id]
                else:
                    due.append(trip_id)
        for trip_id in due:
            self._bus.publish(TRIP_CHECK_DUE, {"trip_id": trip_id, "now": fmt_dt(now)})
        return len(due)


class LocalInboxNotifier:
    """Stores notifications in the trip's inbox (shown in the UI) and logs them."""

    def __init__(self, repo):
        self._repo = repo
        self._subscriptions: dict[str, str] = {}

    def subscribe(self, trip_id: str, contact: str) -> None:
        self._subscriptions[trip_id] = contact

    def unsubscribe(self, trip_id: str) -> None:
        self._subscriptions.pop(trip_id, None)

    def send(self, trip_id: str, contact: str, subject: str, message: str, kind: str, sms: str = "") -> None:
        self._repo.add_inbox(
            trip_id,
            {
                "trip_id": trip_id,
                "to": contact or "(no contact: in-app only)",
                "kind": kind,
                "subject": subject,
                "message": message,
                "sms": sms,
                "sent_at": fmt_dt(now_ist()),
                "channel": "local-inbox",
            },
        )
        log.info("NOTIFY %s -> %s: %s", trip_id, contact or "-", subject)
