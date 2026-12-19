"""Wires ports to adapters. FOGMODE_ENV=local (default) uses the local stand-ins."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from typing import Any

from .engine import DEFAULT_PARAMS, Params
from .ports import EventBus, Notifier, Scheduler, Table
from .repository import Repository
from .timetable import Timetable
from .weather import NoWeather, OpenMeteo, WeatherProvider


@dataclass
class Services:
    table: Table
    repo: Repository
    bus: EventBus
    scheduler: Scheduler
    notifier: Notifier
    timetable: Timetable
    params: Params = DEFAULT_PARAMS
    weather: WeatherProvider = NoWeather()
    railradar: Any = None  # RailRadar client when RAILRADAR_API_KEY is set (real trains), else None


_services: Services | None = None
_lock = threading.Lock()


def build_local(data_file: str | None = None, raise_errors: bool = False) -> Services:
    from .adapters.local import LocalEventBus, LocalInboxNotifier, LocalScheduler, LocalTable
    from .events import CONNECTION_RISK_CHANGED, TRAIN_STATUS_UPDATED, TRIP_CHECK_DUE
    from .handlers import notifier as notifier_handler
    from .handlers import risk_evaluator

    table = LocalTable(data_file)
    repo = Repository(table)
    bus = LocalEventBus(raise_errors=raise_errors)
    # These subscriptions are the local equivalent of the EventBridge rules.
    bus.subscribe(TRAIN_STATUS_UPDATED, risk_evaluator.handler)
    bus.subscribe(TRIP_CHECK_DUE, risk_evaluator.handler)
    bus.subscribe(CONNECTION_RISK_CHANGED, notifier_handler.handler)
    return Services(
        table=table,
        repo=repo,
        bus=bus,
        scheduler=LocalScheduler(bus),
        notifier=LocalInboxNotifier(repo),
        timetable=Timetable.load(os.environ.get("FOGMODE_TIMETABLE")),
        # Live trips ask Open-Meteo; FOGMODE_WEATHER=off (tests, offline demos) skips it.
        weather=NoWeather() if os.environ.get("FOGMODE_WEATHER", "open-meteo") == "off" else OpenMeteo(),
        railradar=_railradar(table),
    )


def _railradar(table: Table) -> Any:
    """Real train data stays off unless a key is configured (FOGMODE_RAILRADAR=off forces it off)."""
    if os.environ.get("FOGMODE_RAILRADAR") == "off":
        return None
    from .railradar import RailRadar, load_key

    key = load_key()
    return RailRadar(key, table) if key else None


def get_services() -> Services:
    global _services
    with _lock:
        if _services is None:
            env = os.environ.get("FOGMODE_ENV", "local")
            if env != "local":
                raise NotImplementedError(
                    f"FOGMODE_ENV={env!r}: cloud adapters are not built yet. Use FOGMODE_ENV=local."
                )
            _services = build_local(os.environ.get("FOGMODE_DATA_FILE"))
        return _services


def set_services(services: Services | None) -> None:
    """Install a specific container (tests) or clear it so the next call rebuilds."""
    global _services
    with _lock:
        _services = services
