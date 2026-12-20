"""Domain models. Plain dataclasses with explicit (de)serialisation to JSON-safe dicts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .timeutil import fmt_dt, parse_dt


class State:
    ON_TRACK = "ON_TRACK"
    WATCH = "WATCH"
    AT_RISK = "AT_RISK"
    LIKELY_MISSED = "LIKELY_MISSED"
    CONNECTED = "CONNECTED"
    MISSED = "MISSED"

    LEVELS = (ON_TRACK, WATCH, AT_RISK, LIKELY_MISSED)
    TERMINAL = frozenset({CONNECTED, MISSED})

    @classmethod
    def level(cls, state: str | None) -> int:
        return cls.LEVELS.index(state) if state in cls.LEVELS else 0


class AlertKind:
    AT_RISK = "AT_RISK"
    LIKELY_MISSED = "LIKELY_MISSED"
    ALL_CLEAR = "ALL_CLEAR"
    MISSED = "MISSED"
    CONNECTED = "CONNECTED"


MOBILITY_PROFILES = ("normal", "luggage", "assisted")


@dataclass
class Station:
    code: str
    name: str
    transfer_min: float
    transfer_typical: float
    transfer_max: float
    platforms: int = 0  # 0 = no public source has a count
    lat: float | None = None
    lng: float | None = None
    name_hi: str | None = None
    access: dict[str, Any] | None = None  # help for travellers who need assistance (sample text)
    facilities: dict[str, Any] | None = None  # waiting rooms, food, cloak room (sample text)
    platforms_source: str | None = None  # where the platform count comes from, e.g. "Wikidata"

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass(frozen=True)
class FogForecast:
    """How foggy it is expected to be near the interchange around arrival time."""

    severity: float  # 0 = clear, 1 = dense fog
    visibility_m: float | None
    source: str  # e.g. "Open-Meteo forecast" or "simulated (demo)"
    for_time: str = ""  # the hour the forecast is for (ISO)

    @property
    def label(self) -> str:
        if self.severity >= 0.9:
            return "dense fog"
        if self.severity >= 0.5:
            return "fog"
        if self.severity > 0:
            return "mist"
        return "clear"

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "visibility_m": self.visibility_m,
            "label": self.label,
            "source": self.source,
            "for_time": self.for_time,
        }


@dataclass
class TimetableEntry:
    train_no: str
    name: str
    from_code: str
    to_code: str
    dep: str  # "HH:MM" at from_code
    arr: str  # "HH:MM" at to_code
    arr_day_offset: int = 0
    dep_platform: str | None = None
    arr_platform: str | None = None
    origin_day_offset: int = 0  # days between the train leaving its origin and leaving from_code


@dataclass
class Leg:
    index: int
    train_no: str
    train_name: str
    from_code: str
    to_code: str
    date: str  # date the train leaves from_code (YYYY-MM-DD)
    sched_dep: datetime
    sched_arr: datetime
    dep_platform: str | None = None
    arr_platform: str | None = None
    feed_key: str = ""
    origin_date: str | None = None  # the date the train left its origin (live-status lookups need it)

    def to_dict(self) -> dict[str, Any]:
        d = dict(self.__dict__)
        d["sched_dep"] = fmt_dt(self.sched_dep)
        d["sched_arr"] = fmt_dt(self.sched_arr)
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Leg:
        return cls(
            index=int(d["index"]),
            train_no=d["train_no"],
            train_name=d["train_name"],
            from_code=d["from_code"],
            to_code=d["to_code"],
            date=d["date"],
            sched_dep=parse_dt(d["sched_dep"]),
            sched_arr=parse_dt(d["sched_arr"]),
            dep_platform=d.get("dep_platform"),
            arr_platform=d.get("arr_platform"),
            feed_key=d.get("feed_key", ""),
            origin_date=d.get("origin_date"),
        )


@dataclass
class Trip:
    trip_id: str
    legs: list[Leg]
    contact: str = ""
    mobility: str = "normal"
    mode: str = "demo"  # "demo" (simulated feed and clock) or "live" (real clock)
    scenario: str | None = None
    state: str = State.ON_TRACK
    created_at: datetime | None = None
    last_eval_at: datetime | None = None
    last_alerts: dict[str, str] = field(default_factory=dict)  # alert kind -> iso time
    risk_alert_active: bool = False
    sleep: bool = False  # hold risk alerts until shortly before the connection
    pending_alert: dict[str, Any] | None = None  # an alert held back by sleep mode
    told_risk: bool = False  # the traveller has actually been sent a risk alert (not taken back)
    made_it: dict[str, Any] | None = None  # the traveller said they caught the connection
    outcome: dict[str, Any] | None = None  # the traveller's answer to "did you make it?" (yes or no)
    switches: list[dict[str, Any]] = field(default_factory=list)  # connections they moved away from
    share_token: str | None = None  # read-only link for family / whoever is picking them up
    lang: str = "en"  # language of the explanation and alerts: "en" or "hi"
    source: str = "sample"  # "sample" (invented demo timetable) or "railradar" (real trains)
    last_polled_at: datetime | None = None  # last live-status poll (real trains)
    owner_hash: str | None = None  # SHA-256 of the secret key the creator's browser holds (never sent out)
    owner_key: str | None = None  # the key itself: only set right after creation, never stored

    @property
    def leg1(self) -> Leg:
        return self.legs[0]

    @property
    def leg2(self) -> Leg:
        return self.legs[1]

    @property
    def interchange(self) -> str:
        return self.leg1.to_code

    def meta_dict(self) -> dict[str, Any]:
        return {
            "trip_id": self.trip_id,
            "contact": self.contact,
            "mobility": self.mobility,
            "mode": self.mode,
            "scenario": self.scenario,
            "state": self.state,
            "created_at": fmt_dt(self.created_at) if self.created_at else None,
            "last_eval_at": fmt_dt(self.last_eval_at) if self.last_eval_at else None,
            "last_alerts": dict(self.last_alerts),
            "risk_alert_active": self.risk_alert_active,
            "sleep": self.sleep,
            "pending_alert": self.pending_alert,
            "told_risk": self.told_risk,
            "made_it": self.made_it,
            "outcome": self.outcome,
            "switches": list(self.switches),
            "share_token": self.share_token,
            "lang": self.lang,
            "source": self.source,
            "last_polled_at": fmt_dt(self.last_polled_at) if self.last_polled_at else None,
            "owner_hash": self.owner_hash,
        }

    def to_dict(self) -> dict[str, Any]:
        d = self.meta_dict()
        d["legs"] = [leg.to_dict() for leg in self.legs]
        return d

    @classmethod
    def from_parts(cls, meta: dict[str, Any], legs: list[Leg]) -> Trip:
        return cls(
            trip_id=meta["trip_id"],
            legs=sorted(legs, key=lambda leg: leg.index),
            contact=meta.get("contact") or "",
            mobility=meta.get("mobility") or "normal",
            mode=meta.get("mode") or "demo",
            scenario=meta.get("scenario"),
            state=meta.get("state") or State.ON_TRACK,
            created_at=parse_dt(meta["created_at"]) if meta.get("created_at") else None,
            last_eval_at=parse_dt(meta["last_eval_at"]) if meta.get("last_eval_at") else None,
            last_alerts=dict(meta.get("last_alerts") or {}),
            risk_alert_active=bool(meta.get("risk_alert_active")),
            sleep=bool(meta.get("sleep")),
            pending_alert=meta.get("pending_alert"),
            told_risk=bool(meta.get("told_risk")),
            made_it=meta.get("made_it"),
            outcome=meta.get("outcome"),
            switches=list(meta.get("switches") or []),
            share_token=meta.get("share_token"),
            lang=meta.get("lang") or "en",
            source=meta.get("source") or "sample",
            last_polled_at=parse_dt(meta["last_polled_at"]) if meta.get("last_polled_at") else None,
            owner_hash=meta.get("owner_hash"),
        )


@dataclass
class Observation:
    """One running-status report for a train: 'expected to arrive delay_min late'."""

    feed_key: str
    reported_at: datetime
    delay_min: float
    source: str = "feed"
    station: str | None = None
    arrived: bool = False

    def to_dict(self) -> dict[str, Any]:
        d = dict(self.__dict__)
        d["reported_at"] = fmt_dt(self.reported_at)
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Observation:
        return cls(
            feed_key=d["feed_key"],
            reported_at=parse_dt(d["reported_at"]),
            delay_min=float(d["delay_min"]),
            source=d.get("source") or "feed",
            station=d.get("station"),
            arrived=bool(d.get("arrived")),
        )


@dataclass
class Alert:
    alert_id: str
    trip_id: str
    at: datetime
    kind: str
    subject: str
    message: str
    p_miss: float = 0.0
    confident: bool = True
    delivered: bool = True  # False: decided, but held back by sleep mode
    sms: str = ""  # the same alert in at most 160 plain characters

    def to_dict(self) -> dict[str, Any]:
        d = dict(self.__dict__)
        d["at"] = fmt_dt(self.at)
        return d
