"""Wires ports to adapters. FOGMODE_ENV=local (default) uses the local stand-ins; FOGMODE_ENV=aws uses
DynamoDB, EventBridge, EventBridge Scheduler and the cloud notifier (settings come from the Lambda environment)."""

from __future__ import annotations

import logging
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
    from .adapters.local import LocalInboxNotifier, LocalScheduler, LocalTable

    table = LocalTable(data_file)
    repo = Repository(table)
    bus = _in_process_bus(raise_errors)
    return Services(
        table=table,
        repo=repo,
        bus=bus,
        scheduler=LocalScheduler(bus),
        notifier=LocalInboxNotifier(repo),
        timetable=Timetable.load(os.environ.get("FOGMODE_TIMETABLE")),
        weather=_weather(),
        railradar=_railradar(table),
    )


def build_aws() -> Services:
    """The Lambda wiring. Names and ARNs come from the environment the deployment template sets."""
    from .adapters.aws import CloudNotifier, DynamoTable, EventBridgeBus, EventBridgeScheduler

    env = os.environ
    table = DynamoTable(env["FOGMODE_TABLE"])
    repo = Repository(table)

    def trip_mode(trip_id: str) -> str | None:
        meta = table.get(f"TRIP#{trip_id}", "META")
        return meta.get("mode") if meta else None

    bus = EventBridgeBus(env["FOGMODE_BUS"], _in_process_bus(), trip_mode)
    _load_railradar_key()
    return Services(
        table=table,
        repo=repo,
        bus=bus,
        scheduler=EventBridgeScheduler(env["FOGMODE_SCHEDULE_GROUP"], env["FOGMODE_BUS_ARN"],
                                       env["FOGMODE_SCHEDULER_ROLE_ARN"]),
        notifier=CloudNotifier(repo, env.get("FOGMODE_EMAIL_FROM") or None),
        timetable=Timetable.load(env.get("FOGMODE_TIMETABLE")),
        weather=_weather(),
        railradar=_railradar(table),
    )


def _in_process_bus(raise_errors: bool = False):
    """Handlers called in-process, in order: the whole bus locally, and demo journeys on AWS."""
    from .adapters.local import LocalEventBus
    from .events import CONNECTION_RISK_CHANGED, TRAIN_STATUS_UPDATED, TRIP_CHECK_DUE
    from .handlers import notifier as notifier_handler
    from .handlers import risk_evaluator

    bus = LocalEventBus(raise_errors=raise_errors)
    # These subscriptions mirror the EventBridge rules in infra/template.yaml.
    bus.subscribe(TRAIN_STATUS_UPDATED, risk_evaluator.handler)
    bus.subscribe(TRIP_CHECK_DUE, risk_evaluator.handler)
    bus.subscribe(CONNECTION_RISK_CHANGED, notifier_handler.handler)
    return bus


def _weather() -> WeatherProvider:
    # Live trips ask Open-Meteo; FOGMODE_WEATHER=off (tests, offline demos) skips it.
    return NoWeather() if os.environ.get("FOGMODE_WEATHER", "open-meteo") == "off" else OpenMeteo()


def _load_railradar_key() -> None:
    """On AWS the RailRadar key is a SecureString in SSM Parameter Store, read once per cold start."""
    name = os.environ.get("FOGMODE_RAILRADAR_PARAM")
    if not name or os.environ.get("RAILRADAR_API_KEY"):
        return
    import boto3

    try:
        value = boto3.client("ssm").get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]
        os.environ["RAILRADAR_API_KEY"] = value
    except Exception:  # no parameter: real trains stay off, demo journeys still work
        logging.getLogger("fogmode.config").warning("RailRadar key %s not readable; real trains off", name)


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
            if env == "aws":
                _services = build_aws()
            elif env == "local":
                _services = build_local(os.environ.get("FOGMODE_DATA_FILE"))
            else:
                raise ValueError(f"FOGMODE_ENV={env!r}: use local or aws")
        return _services


def set_services(services: Services | None) -> None:
    """Install a specific container (tests) or clear it so the next call rebuilds."""
    global _services
    with _lock:
        _services = services
