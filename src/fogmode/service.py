"""Application use-cases. Handlers call these; these call the engine and the ports."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Any

from . import directory, engine
from .config import Services
from .events import CONNECTION_RISK_CHANGED, TRAIN_STATUS_UPDATED, TRIP_CHECK_DUE
from .i18n import LANGS, SMS_LIMIT, lang_or_default, station_name, t
from .models import MOBILITY_PROFILES, Alert, AlertKind, FogForecast, Observation, State, Station, Trip
from .scenarios import SCENARIOS
from .timetable import TimetableError
from .timeutil import add_minutes, combine, fmt_dt, hhmm, minutes_between, now_ist, parse_day, parse_dt
from .weather import DEMO_VISIBILITY, simulated_forecast

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CODE_RE = re.compile(r"^[A-Z]{1,6}$")  # Indian Railways station codes
TRAIN_RE = re.compile(r"^[0-9A-Z]{1,8}$")  # train numbers (5 digits today; a little room for others)
MAX_CONTACT_LEN = 100
PHONE_RE = re.compile(r"^\+?[0-9 ]{8,15}$")
SIM_STEP_MIN = 10
SIM_START_T = -180


class ServiceError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ---- catalog --------------------------------------------------------------------------------


def catalog(svc: Services) -> dict[str, Any]:
    tt = svc.timetable
    return {
        "stations": [s.to_dict() for s in tt.stations()],
        "corridors": tt.corridors(),
        "scenarios": [s.to_dict() for s in SCENARIOS.values()],
        "mobility_profiles": list(MOBILITY_PROFILES),
        "data_note": tt.note,
    }


SOURCES = ("sample", "railradar")


def timetable_for(svc: Services, source: str | None):
    """The sample timetable, or real trains from RailRadar (only when a key is configured)."""
    if source in (None, "", "sample"):
        return svc.timetable
    if source != "railradar":
        raise ServiceError(f"source must be one of {', '.join(SOURCES)}")
    if svc.railradar is None:
        raise ServiceError("Real train data is off: add RAILRADAR_API_KEY to a local .env file and restart", 409)
    return svc.railradar.timetable


def leg1_options(svc: Services, from_code: str, via: str, day: str, source: str | None = None) -> list[dict[str, Any]]:
    from_code, via = _code(from_code, "from"), _code(via, "via")
    tt = timetable_for(svc, source)
    _check_day(day)
    if source == "railradar":
        start = combine(day, "00:00")
        return [leg.to_dict() for leg in tt.departures(from_code.upper(), via.upper(), start, 24)
                if leg.date == parse_day(day).isoformat()]
    return [tt.make_leg(e, day, 1).to_dict() for e in tt.trains(from_code, via)]


def leg2_options(svc: Services, from_code: str, via: str, to: str, day: str, leg1_train: str,
                 source: str | None = None) -> list[dict]:
    from_code, via, to = _code(from_code, "from"), _code(via, "via"), _code(to, "to")
    leg1_train = _train(leg1_train, "leg1_train")
    tt = timetable_for(svc, source)
    _check_day(day)
    try:
        leg1 = tt.make_leg(tt.entry(leg1_train, from_code, via), day, 1)
        opts = tt.connection_options(leg1, to)
    except TimetableError as e:
        raise ServiceError(str(e)) from None
    return [{**o["leg"].to_dict(), "gap_min": o["gap_min"], "buffer_min": o["buffer_min"]} for o in opts]


# ---- before you travel: connection check, fog tonight, station guide ------------------------------


def check_connection(svc: Services, from_code: str, via: str, to: str, day: str, leg1_train: str,
                     mobility: str = "normal", source: str | None = None) -> dict[str, Any]:
    from . import planner

    if mobility not in MOBILITY_PROFILES:
        raise ServiceError(f"mobility must be one of {', '.join(MOBILITY_PROFILES)}")
    from_code, via, to = _code(from_code, "from"), _code(via, "via"), _code(to, "to")
    leg1_train = _train(leg1_train, "leg1_train")
    tt = timetable_for(svc, source)
    _check_day(day)
    try:
        leg1 = tt.make_leg(tt.entry(leg1_train, from_code, via), day, 1).to_dict()
        station = tt.station(via)
    except TimetableError as e:
        raise ServiceError(str(e)) from None
    options = leg2_options(svc, from_code, via, to, day, leg1_train, source)
    return planner.check_connection(station, leg1, options, mobility, learned_transfer(svc, via, "live"))


def fog_tonight(svc: Services, now: datetime | None = None) -> dict[str, Any]:
    from . import planner

    return planner.fog_tonight(svc.timetable.stations(), svc.weather, now)


def station_view(svc: Services, code: str) -> dict[str, Any]:
    tt = svc.timetable
    try:
        st = tt.station(code.upper())
    except TimetableError as e:
        found = directory.lookup(code)
        if not found:
            raise ServiceError(str(e), 404) from None
        # A real station outside the sample corridors: names, location and platforms only.
        return {"station": found, "in_sample": False, "departures": [], "arrivals": [], "learned": None,
                "data_note": directory.SOURCES}
    deps = sorted((e for e in tt.entries() if e.from_code == st.code), key=lambda e: e.dep)
    arrs = sorted((e for e in tt.entries() if e.to_code == st.code), key=lambda e: e.arr)
    learned = learned_transfer(svc, st.code, "live")

    def row(e: Any, other: str, at: str, pf: str | None) -> dict[str, Any]:
        return {"train_no": e.train_no, "name": e.name, "station": other, "time": at, "platform": pf}

    return {
        "station": st.to_dict(),
        "departures": [row(e, e.to_code, e.dep, e.dep_platform) for e in deps],
        "arrivals": [row(e, e.from_code, e.arr, e.arr_platform) for e in arrs],
        "learned": {"reports": learned[0], "mean_min": round(learned[1], 1)} if learned else None,
        "data_note": tt.note,
        "in_sample": True,
        "sources": directory.SOURCES,
    }


def station_search(query: str) -> dict[str, Any]:
    if len(query.strip()) > 40:
        raise ServiceError("search text is too long")
    return {"stations": directory.search(query), "sources": directory.SOURCES}


def _check_day(day: str) -> None:
    try:
        parse_day(day)
    except (TypeError, ValueError):
        raise ServiceError("date must be YYYY-MM-DD") from None


def _code(value: Any, field: str = "station") -> str:
    code = str(value or "").strip().upper()
    if not CODE_RE.match(code):
        raise ServiceError(f"{field} must be a station code of 1 to 6 letters, e.g. NDLS")
    return code


def _train(value: Any, field: str = "train_no") -> str:
    no = str(value or "").strip().upper()
    if not TRAIN_RE.match(no):
        raise ServiceError(f"{field} must be a train number, e.g. 12230")
    return no


# ---- trips ----------------------------------------------------------------------------------


def create_trip(svc: Services, body: dict[str, Any]) -> Trip:
    source = body.get("source") or "sample"
    tt = timetable_for(svc, source)
    if source == "railradar":
        body = {**body, "mode": "live"}
    required = ("from", "via", "to", "date", "leg1_train", "leg2_train")
    missing = [k for k in required if not body.get(k)]
    if missing:
        raise ServiceError(f"Missing fields: {', '.join(missing)}")
    body = {**body, **{k: _code(body[k], k) for k in ("from", "via", "to")},
            **{k: _train(body[k], k) for k in ("leg1_train", "leg2_train")}}
    if body.get("leg2_date"):
        _check_day(body["leg2_date"])

    mode = body.get("mode", "demo")
    if mode not in ("demo", "live"):
        raise ServiceError("mode must be 'demo' or 'live'")
    scenario = body.get("scenario") or ("creeping_delay" if mode == "demo" else None)
    if mode == "demo" and scenario not in SCENARIOS:
        raise ServiceError(f"Unknown scenario '{scenario}'")
    mobility = body.get("mobility") or "normal"
    if mobility not in MOBILITY_PROFILES:
        raise ServiceError(f"mobility must be one of {', '.join(MOBILITY_PROFILES)}")
    contact = str(body.get("contact") or "").strip()
    if contact and (len(contact) > MAX_CONTACT_LEN or not (EMAIL_RE.match(contact) or PHONE_RE.match(contact))):
        raise ServiceError("contact must be an email address or a phone number")
    _check_day(body["date"])

    try:
        leg1 = tt.make_leg(tt.entry(body["leg1_train"], body["from"], body["via"]), body["date"], 1)
        options = tt.connection_options(leg1, body["to"])
    except TimetableError as e:
        raise ServiceError(str(e)) from None
    match = [
        o["leg"]
        for o in options
        if o["leg"].train_no == body["leg2_train"] and (not body.get("leg2_date") or o["leg"].date == body["leg2_date"])
    ]
    if not match:
        raise ServiceError(
            f"Train {body['leg2_train']} is not a feasible connection after {leg1.train_no} at {leg1.to_code}"
        )
    leg2 = match[0]
    if source == "railradar":
        try:  # the full schedule tells us the day the connection leaves its origin (for live status)
            leg2 = tt.make_leg(tt.entry(leg2.train_no, leg2.from_code, leg2.to_code), leg2.date, 2)
        except TimetableError as e:
            raise ServiceError(str(e)) from None

    now = now_ist()
    if mode == "live" and now >= leg2.sched_dep:
        raise ServiceError("That connection has already departed. Pick a later trip, or use demo mode.")

    trip_id = uuid.uuid4().hex  # 128 random bits: not guessable
    owner_key = secrets.token_urlsafe(24)
    if mode == "demo":
        # Demo trips get their own private feed, so simulated reports never touch real ones.
        leg1.feed_key += f"#SIM#{trip_id}"
        leg2.feed_key += f"#SIM#{trip_id}"
    trip = Trip(
        trip_id=trip_id,
        legs=[leg1, leg2],
        contact=contact,
        mobility=mobility,
        mode=mode,
        scenario=scenario if mode == "demo" else None,
        created_at=now,
        sleep=bool(body.get("sleep")),
        lang=_lang(body.get("lang")),
        source=source,
        owner_hash=_hash_key(owner_key),
        owner_key=owner_key,
    )
    svc.repo.save_trip(trip)
    svc.notifier.subscribe(trip_id, contact)

    if mode == "demo":
        _start_sim(svc, trip)
    else:
        svc.scheduler.schedule_trip_checks(trip_id, until=leg2.sched_dep + timedelta(minutes=30))
        svc.bus.publish(TRIP_CHECK_DUE, {"trip_id": trip_id, "now": fmt_dt(now)})
    saved = svc.repo.get_trip(trip_id)
    saved.owner_key = owner_key  # type: ignore[union-attr]  # handed out once, never stored
    return saved  # type: ignore[return-value]


def _lang(value: Any) -> str:
    if value in (None, ""):
        return "en"
    if value not in LANGS:
        raise ServiceError(f"lang must be one of {', '.join(LANGS)}")
    return value


def update_settings(svc: Services, trip_id: str, body: dict[str, Any]) -> Trip:
    trip = svc.repo.get_trip(trip_id)
    if not trip:
        raise ServiceError("Trip not found", 404)
    if "sleep" in body:
        trip.sleep = bool(body["sleep"])
    relang = "lang" in body and _lang(body["lang"]) != trip.lang
    if "lang" in body:
        trip.lang = _lang(body["lang"])
    svc.repo.save_trip_meta(trip)
    if relang and trip.state not in State.TERMINAL and trip.last_eval_at:
        # Re-explain the latest check in the new language (same time, so no decision changes).
        evaluate_trip(svc, trip_id, trip.last_eval_at)
    return trip


def _trip_now(svc: Services, trip: Trip) -> datetime:
    """The trip's clock: simulated time for demo trips, the real clock for live ones."""
    if trip.mode == "demo":
        sim = svc.repo.get_sim(trip.trip_id)
        if sim:
            return parse_dt(sim["now"])
    return now_ist()


def switch_connection(svc: Services, trip_id: str, body: dict[str, Any]) -> Trip:
    """Move the trip onto a later second train (from an alert's options), and keep watching."""
    repo = svc.repo
    trip = repo.get_trip(trip_id)
    if not trip:
        raise ServiceError("Trip not found", 404)
    if trip.made_it:
        raise ServiceError("You already told us you made your connection")
    train_no, day = body.get("train_no"), body.get("date")
    if not train_no:
        raise ServiceError("Missing field: train_no")
    train_no = _train(train_no)
    if day:
        _check_day(day)
    now = _trip_now(svc, trip)
    options = timetable_for(svc, trip.source).connection_options(trip.leg1, trip.leg2.to_code, hours=24)
    match = [o["leg"] for o in options if o["leg"].train_no == train_no and (not day or o["leg"].date == day)]
    match = [leg for leg in match if leg.sched_dep > now and leg.sched_dep > trip.leg2.sched_dep]
    if not match:
        raise ServiceError(f"Train {train_no} is not a later connection you can still catch")
    new = match[0]
    old = trip.leg2
    if trip.mode == "demo":
        new.feed_key += f"#SIM#{trip_id}"
    trip.legs = [trip.leg1, new]
    trip.switches.append({"at": fmt_dt(now), "from_train": old.train_no, "to_train": new.train_no,
                          "from_dep": fmt_dt(old.sched_dep), "to_dep": fmt_dt(new.sched_dep)})
    trip.state = State.ON_TRACK
    trip.last_alerts, trip.risk_alert_active, trip.told_risk, trip.pending_alert = {}, False, False, None
    repo.save_trip(trip)
    svc.notifier.send(
        trip_id, trip.contact,
        t(trip.lang, "subj.SWITCHED", route=f"{trip.leg1.train_no} → {new.train_no} at {trip.interchange}"),
        t(trip.lang, "body.switched", old=old.train_no, old_dep=hhmm(old.sched_dep), new=new.train_no,
          name=new.train_name, dep=hhmm(new.sched_dep), to=new.to_code, arr=hhmm(new.sched_arr)),
        "SWITCHED",
    )
    if trip.mode == "demo":
        sim = repo.get_sim(trip_id)
        if sim:
            sim["done"] = False
            repo.save_sim(trip_id, sim)
    else:
        svc.scheduler.schedule_trip_checks(trip_id, until=new.sched_dep + timedelta(minutes=30))
    svc.bus.publish(TRIP_CHECK_DUE, {"trip_id": trip_id, "now": fmt_dt(now)})
    return repo.get_trip(trip_id)  # type: ignore[return-value]


def made_it(svc: Services, trip_id: str, body: dict[str, Any]) -> Trip:
    """The traveller is on the connecting train. Optionally they say how long the change took."""
    repo = svc.repo
    trip = repo.get_trip(trip_id)
    if not trip:
        raise ServiceError("Trip not found", 404)
    transfer = body.get("transfer_min")
    if transfer not in (None, ""):
        try:
            transfer = float(transfer)
        except (TypeError, ValueError):
            raise ServiceError("transfer_min must be a number") from None
        if not 1 <= transfer <= 120:
            raise ServiceError("transfer_min must be between 1 and 120")
    else:
        transfer = None
    now = _trip_now(svc, trip)
    trip.made_it = {"at": fmt_dt(now), "transfer_min": transfer}
    same_platform = trip.leg1.arr_platform and trip.leg1.arr_platform == trip.leg2.dep_platform
    if transfer is not None and not same_platform:
        svc.repo.add_transfer_report(
            trip.interchange,
            trip_id,
            {
                "minutes": transfer,
                "mobility": trip.mobility,
                "normalized_min": round(transfer / svc.params.mobility_factor(trip.mobility), 1),
                "arr_platform": trip.leg1.arr_platform,
                "dep_platform": trip.leg2.dep_platform,
                "at": fmt_dt(now),
                "mode": trip.mode,
            },
        )
    trip.state = State.CONNECTED
    trip.pending_alert = None
    _record_outcome(svc, trip, True, now)
    repo.save_trip_meta(trip)
    svc.scheduler.cancel_trip_checks(trip_id)
    if trip.mode == "demo":
        sim = repo.get_sim(trip_id)
        if sim:
            sim["done"] = True
            repo.save_sim(trip_id, sim)
    return trip


def report_outcome(svc: Services, trip_id: str, body: dict[str, Any]) -> Trip:
    """The traveller's answer to "did you make your connection?"."""
    made = body.get("made_it")
    if not isinstance(made, bool):
        raise ServiceError("made_it must be true or false")
    if made:
        return made_it(svc, trip_id, body)
    trip = svc.repo.get_trip(trip_id)
    if not trip:
        raise ServiceError("Trip not found", 404)
    trip.made_it = None
    trip.state = State.MISSED
    trip.pending_alert = None
    _record_outcome(svc, trip, False, _trip_now(svc, trip))
    svc.repo.save_trip_meta(trip)
    svc.scheduler.cancel_trip_checks(trip_id)
    return trip


OUTCOME_HORIZON_MIN = 60  # score what Fog Mode said an hour before the connection, when it still mattered


def _prediction_before(svc: Services, trip: Trip, minutes: float) -> float | None:
    cutoff = trip.leg2.sched_dep - timedelta(minutes=minutes)
    snaps = svc.repo.snapshots(trip.trip_id)
    before = [s for s in snaps if parse_dt(s["at"]) <= cutoff]
    pick = before[-1] if before else (snaps[0] if snaps else None)
    return float(pick["p_miss"]) if pick else None


def _record_outcome(svc: Services, trip: Trip, made: bool, now: datetime) -> None:
    trip.outcome = {"made_it": made, "at": fmt_dt(now)}
    svc.repo.put_outcome(trip.mode, trip.trip_id, {
        "made_it": made, "at": fmt_dt(now), "station": trip.interchange, "source": trip.source,
        "p_miss": _prediction_before(svc, trip, OUTCOME_HORIZON_MIN),
    })


def outcome_stats(svc: Services, scope: str = "live") -> dict[str, Any]:
    """How the percentages did on real journeys, from travellers' answers. Honest about small numbers."""
    rows = [r for r in svc.repo.outcomes(scope) if r.get("p_miss") is not None]
    answers = svc.repo.outcomes(scope)
    out: dict[str, Any] = {"scope": scope, "answers": len(answers),
                           "missed": sum(1 for r in answers if not r["made_it"]), "scored": len(rows)}
    if not rows:
        return {**out, "brier": None, "bins": []}
    ys = [0.0 if r["made_it"] else 1.0 for r in rows]
    ps = [float(r["p_miss"]) for r in rows]
    base = sum(ys) / len(ys)
    bins = []
    for lo, hi, label in ((0, 0.3, "under 30%"), (0.3, 0.7, "30–70%"), (0.7, 1.01, "over 70%")):
        idx = [i for i, p in enumerate(ps) if lo <= p < hi]
        if idx:
            bins.append({"bin": label, "count": len(idx),
                         "predicted_pct": round(100 * sum(ps[i] for i in idx) / len(idx), 1),
                         "observed_pct": round(100 * sum(ys[i] for i in idx) / len(idx), 1)})
    return {**out, "brier": round(sum((p - y) ** 2 for p, y in zip(ps, ys, strict=True)) / len(rows), 4),
            "brier_baseline": round(sum((base - y) ** 2 for y in ys) / len(ys), 4), "bins": bins}


def create_share(svc: Services, trip_id: str) -> str:
    trip = svc.repo.get_trip(trip_id)
    if not trip:
        raise ServiceError("Trip not found", 404)
    if not trip.share_token:
        trip.share_token = secrets.token_urlsafe(12)
        svc.repo.put_share(trip.share_token, trip_id)
        svc.repo.save_trip_meta(trip)
    return trip.share_token


def revoke_share(svc: Services, trip_id: str) -> None:
    trip = svc.repo.get_trip(trip_id)
    if not trip:
        raise ServiceError("Trip not found", 404)
    if trip.share_token:
        svc.repo.delete_share(trip.share_token)
        trip.share_token = None
        svc.repo.save_trip_meta(trip)


def shared_view(svc: Services, token: str) -> dict[str, Any]:
    """What a shared link shows: the journey and the risk, never the traveller's contact or messages."""
    trip_id = svc.repo.get_share(token) if token else None
    trip = svc.repo.get_trip(trip_id) if trip_id else None
    if not trip or trip.share_token != token:
        raise ServiceError("This link has expired or was turned off", 404)
    latest = svc.repo.latest_snapshot(trip.trip_id) or {}
    keep = ("at", "state", "p_miss", "headline", "est_arrival", "arrival_sigma_min", "destination_eta",
            "explanation", "alternatives", "fog", "last_reported_delay", "staleness_min", "slack_min")
    legs = [
        {k: leg.to_dict()[k] for k in ("train_no", "train_name", "from_code", "to_code", "sched_dep", "sched_arr",
                                        "dep_platform", "arr_platform")}
        for leg in trip.legs
    ]
    tt = timetable_for(svc, trip.source)
    return {
        "mode": trip.mode,
        "state": trip.state,
        "legs": legs,
        "stations": {c: tt.station(c).name for c in {legs[0]["from_code"], legs[0]["to_code"], legs[1]["to_code"]}},
        "latest": {k: latest.get(k) for k in keep} if latest else None,
        "history": [{"at": s["at"], "p_miss": s["p_miss"], "state": s["state"]}
                    for s in svc.repo.snapshots(trip.trip_id)],
        "made_it": trip.made_it,
        "switched": bool(trip.switches),
    }


def delete_trip(svc: Services, trip_id: str) -> None:
    trip = svc.repo.get_trip(trip_id)
    if not trip:
        raise ServiceError("Trip not found", 404)
    if trip.share_token:
        svc.repo.delete_share(trip.share_token)
    svc.scheduler.cancel_trip_checks(trip_id)
    svc.notifier.unsubscribe(trip_id)
    svc.repo.delete_trip(trip_id)


def list_trips(svc: Services, mode: str | None = None, keys: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """The journeys this browser may open: the ones it holds keys for (and any made before keys existed)."""
    out = []
    keys = keys or {}
    for trip in svc.repo.list_trips(mode):
        if not may_access(trip, keys.get(trip.trip_id)):
            continue
        latest = svc.repo.latest_snapshot(trip.trip_id)
        out.append(
            {
                "trip_id": trip.trip_id,
                "mode": trip.mode,
                "scenario": trip.scenario,
                "state": trip.state,
                "p_miss": latest["p_miss"] if latest else None,
                "route": f"{trip.leg1.from_code} → {trip.leg1.to_code} → {trip.leg2.to_code}",
                "trains": f"{trip.leg1.train_no} + {trip.leg2.train_no}",
                "date": trip.leg1.date,
                "created_at": fmt_dt(trip.created_at) if trip.created_at else None,
            }
        )
    return out


# ---- privacy: who may open a journey, and what it shows ---------------------------------------


def _hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def may_access(trip: Trip | None, key: str | None) -> bool:
    """Only the browser that created a journey holds its key. Journeys made before keys existed have none."""
    if trip is None:
        return False
    if trip.owner_hash is None:
        return True
    return bool(key) and hmac.compare_digest(trip.owner_hash, _hash_key(key))


def authorize(svc: Services, trip_id: str, key: str | None) -> None:
    # Same answer for "no such journey" and "not yours", so nobody can probe which journeys exist.
    if not may_access(svc.repo.get_trip(trip_id), key):
        raise ServiceError("Trip not found", 404)


def mask_contact(contact: str | None) -> str:
    """s***@gmail.com or ******4321: enough to recognise your own, useless to a harvester."""
    c = (contact or "").strip()
    if not c:
        return ""
    if "@" in c:
        name, _, domain = c.partition("@")
        return f"{name[:1]}***@{domain}"
    digits = [ch for ch in c if ch.isdigit()]
    return "******" + "".join(digits[-4:])


def trip_view(svc: Services, trip_id: str) -> dict[str, Any]:
    repo = svc.repo
    trip = repo.get_trip(trip_id)
    if not trip:
        raise ServiceError("Trip not found", 404)
    station = timetable_for(svc, trip.source).station(trip.interchange)
    history = [
        {
            "at": s["at"],
            "p_miss": s["p_miss"],
            "state": s["state"],
            "delay_est_min": s["delay_est_min"],
            "arrival_sigma_min": s["arrival_sigma_min"],
            "staleness_min": s["staleness_min"],
            "slack_min": s["slack_min"],
            "confident": s["confident"],
            "alert_kind": s.get("alert_kind"),
            "held": s.get("held", False),
            "decision": s.get("decision", ""),
        }
        for s in repo.snapshots(trip_id)
    ]
    sim = repo.get_sim(trip_id)
    public = trip.to_dict()
    public.pop("owner_hash", None)
    public["contact"] = mask_contact(trip.contact)
    return {
        "trip": public,
        "interchange": station.to_dict(),
        "latest": repo.latest_snapshot(trip_id),
        "history": history,
        "observations": [o.to_dict() for o in repo.observations(trip.leg1.feed_key)],
        "leg2_observations": [o.to_dict() for o in repo.observations(trip.leg2.feed_key)],
        "alerts": repo.alerts(trip_id),
        "inbox": [{**m, "to": mask_contact(m["to"])} if trip.contact and m.get("to") == trip.contact else m
                  for m in repo.inbox(trip_id)],
        "sim": sim,
        "scenario": SCENARIOS[trip.scenario].to_dict() if trip.scenario in SCENARIOS else None,
        "wake_at": fmt_dt(wake_time(trip)),
        "learned": learned_view(svc, trip),
    }


def learned_view(svc: Services, trip: Trip) -> dict[str, Any]:
    lt = learned_transfer(svc, trip.interchange, trip.mode)
    return {
        "scope": trip.mode,
        "transfer": {"station": trip.interchange, "reports": lt[0], "mean_min": round(lt[1], 1)} if lt else None,
        "sources": source_stats(svc, _scope(trip.leg1.feed_key)),
    }


# ---- running status ---------------------------------------------------------------------------


def ingest_status(svc: Services, body: dict[str, Any], observed_at: datetime | None = None) -> dict[str, Any]:
    """A live running-status report (from a feed adapter or a manual / crowd report)."""
    for k in ("train_no", "date", "delay_min"):
        if body.get(k) in (None, ""):
            raise ServiceError(f"Missing field: {k}")
    try:
        delay = float(body["delay_min"])
    except (TypeError, ValueError):
        raise ServiceError("delay_min must be a number") from None
    if not -30 <= delay <= 1440:
        raise ServiceError("delay_min must be between -30 and 1440")
    _check_day(body["date"])
    train_no = _train(body["train_no"])
    station = _code(body["station"]) if body.get("station") else None
    now = now_ist()
    reported_at = observed_at or now
    if not observed_at and body.get("reported_at"):
        try:
            reported_at = parse_dt(str(body["reported_at"]))
        except (TypeError, ValueError):
            raise ServiceError("reported_at must be an ISO date-time") from None
        # A report can't come from the future, and a very old one would only mislead.
        if reported_at > now + timedelta(minutes=5) or reported_at < now - timedelta(days=2):
            raise ServiceError("reported_at must be within the last 2 days")
    source = "".join(ch for ch in str(body.get("source") or "manual report") if ch.isprintable())[:40]
    obs = Observation(
        feed_key=f"{train_no}#{parse_day(body['date']).isoformat()}",
        reported_at=reported_at,
        delay_min=delay,
        source=source or "manual report",
        station=station,
        arrived=bool(body.get("arrived")),
    )
    record_observation(svc, obs)
    return {"feed_key": obs.feed_key, "affected_trips": svc.repo.trip_ids_for_feed(obs.feed_key)}


def record_observation(svc: Services, obs: Observation) -> None:
    svc.repo.add_observation(obs)
    if obs.arrived:
        learn_from_arrival(svc, obs)
    _publish_observation(svc, obs)


# ---- real trains: poll RailRadar while a trip is in progress -------------------------------------

POLL_EVERY_MIN = 15


def poll_real_trains(svc: Services, now: datetime | None = None) -> dict[str, Any]:
    """Fetch running status for live real-train trips. Called every scheduler tick; each trip is polled at
    most every 15 minutes, only from 30 min before the first train leaves until its connection has gone."""
    if svc.railradar is None:
        return {"enabled": False, "polled": 0}
    from .railradar import RailRadarError

    now = now or now_ist()
    polled, errors = 0, []
    for trip in svc.repo.list_trips("live"):
        if trip.source != "railradar" or trip.state in State.TERMINAL:
            continue
        leg1, leg2 = trip.leg1, trip.leg2
        if not (leg1.sched_dep - timedelta(minutes=30) <= now <= leg2.sched_dep + timedelta(minutes=30)):
            continue
        if trip.last_polled_at and minutes_between(trip.last_polled_at, now) < POLL_EVERY_MIN:
            continue
        trip.last_polled_at = now
        svc.repo.save_trip_meta(trip)
        try:
            targets = [(leg1, leg1.to_code)]
            if minutes_between(now, leg2.sched_dep) <= 45:  # the connection's own delay matters near the end
                targets.append((leg2, leg2.from_code))
            for leg, code in targets:
                obs = svc.railradar.observation(leg, code, now)
                polled += 1
                if obs and not _seen(svc, obs):
                    record_observation(svc, obs)
        except RailRadarError as e:
            errors.append(f"{trip.trip_id}: {e}")
    return {"enabled": True, "polled": polled, "errors": errors, **svc.railradar.status()}


def _seen(svc: Services, obs: Observation) -> bool:
    """A cached or unchanged status should not count as a fresh report."""
    return any(o.reported_at == obs.reported_at and o.delay_min == obs.delay_min and o.arrived == obs.arrived
               for o in svc.repo.observations(obs.feed_key))


# ---- learning: which sources to trust, how long changes really take -----------------------------

TRUST_WINDOW_MIN = 180  # score reports made up to this long before the train arrived
TRUST_MIN_REPORTS = 2


def _scope(feed_key: str) -> str:
    return "demo" if "#SIM#" in feed_key else "live"


def learn_from_arrival(svc: Services, arrival: Observation) -> int:
    """Now we know how late the train really was: score every recent report of it, per source."""
    scored = 0
    for o in svc.repo.observations(arrival.feed_key):
        if o.arrived or o.reported_at >= arrival.reported_at:
            continue
        before = minutes_between(o.reported_at, arrival.reported_at)
        if before > TRUST_WINDOW_MIN:
            continue
        # A report made long before arrival cannot know about delay still to come: allow more slack.
        tolerance = 10 + 0.1 * before
        error = abs(o.delay_min - arrival.delay_min)
        scored += svc.repo.add_source_score(
            _scope(arrival.feed_key),
            {
                "source": o.source,
                "feed_key": o.feed_key,
                "reported_at": fmt_dt(o.reported_at),
                "error_min": round(error, 1),
                "right": error <= tolerance,
            },
        )
    return scored


def source_stats(svc: Services, scope: str) -> list[dict[str, Any]]:
    agg: dict[str, list[int]] = {}
    for sc in svc.repo.source_scores(scope):
        n_right = agg.setdefault(sc["source"], [0, 0])
        n_right[0] += 1
        n_right[1] += 1 if sc["right"] else 0
    return [
        {"source": src, "reports": n, "right": r, "trust": round((r + 1) / (n + 2), 3)}
        for src, (n, r) in sorted(agg.items())
    ]


def source_trust(svc: Services, scope: str) -> dict[str, float]:
    """How often each source has been right (smoothed); sources with too few scored reports are left out."""
    return {s["source"]: s["trust"] for s in source_stats(svc, scope) if s["reports"] >= TRUST_MIN_REPORTS}


def learned_transfer(svc: Services, station: str, mode: str) -> tuple[int, float, float] | None:
    """(n, mean, sd) of change times travellers reported at this station, in light-bag minutes."""
    xs = [r["normalized_min"] for r in svc.repo.transfer_reports(station) if r.get("mode") == mode]
    if not xs:
        return None
    mean = sum(xs) / len(xs)
    sd = (sum((x - mean) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5 if len(xs) > 1 else 3.0
    return len(xs), mean, max(1.5, sd)


def _publish_observation(svc: Services, obs: Observation) -> None:
    svc.bus.publish(
        TRAIN_STATUS_UPDATED,
        {
            "feed_key": obs.feed_key,
            "observed_at": fmt_dt(obs.reported_at),
            "delay_min": obs.delay_min,
            "source": obs.source,
            "arrived": obs.arrived,
        },
    )


# ---- evaluation (called by the risk-evaluator handler) ------------------------------------------


def evaluate_trip(svc: Services, trip_id: str, now: datetime) -> engine.Evaluation | None:
    repo, params = svc.repo, svc.params
    trip = repo.get_trip(trip_id)
    if not trip or trip.state in State.TERMINAL:
        return None
    if trip.last_eval_at and now < trip.last_eval_at:
        now = trip.last_eval_at  # late / out-of-order event: never move the clock backwards

    leg1, leg2 = trip.leg1, trip.leg2
    try:
        tt = timetable_for(svc, trip.source)
    except ServiceError:
        return None  # real-train trip, but the RailRadar key was removed: nothing to check against
    station = tt.station(leg1.to_code)
    candidates = tt.departures(leg2.from_code, leg2.to_code, leg1.sched_arr, params.alt_horizon_h)
    fog = trip_fog(svc, trip)
    ev = engine.evaluate(
        leg1=leg1,
        leg2=leg2,
        obs1=repo.observations(leg1.feed_key),
        obs2=repo.observations(leg2.feed_key),
        station=station,
        mobility=trip.mobility,
        prev_state=trip.state,
        last_alerts=trip.last_alerts,
        risk_alert_active=trip.risk_alert_active,
        candidates=candidates,
        now=now,
        params=params,
        fog=fog,
        trust=source_trust(svc, _scope(leg1.feed_key)),
        learned_transfer=learned_transfer(svc, leg1.to_code, trip.mode),
        lang=trip.lang,
    )
    trip.state = ev.state
    trip.last_eval_at = now
    wake = wake_time(trip)
    sleeping = trip.sleep and now < wake
    if ev.alert_kind:
        deliver = True
        if sleeping and ev.alert_kind in SLEEP_HOLDS:
            deliver = False
            ev.decision += f" · held until {hhmm(wake)} (sleep mode)"
        elif ev.alert_kind in (AlertKind.CONNECTED, AlertKind.ALL_CLEAR) and not trip.told_risk:
            deliver = False  # they were never told of a risk (slept through it): nothing to take back
        subject, message = format_alert(trip, ev, station=station)
        alert = Alert(
            alert_id=f"{trip_id}#{fmt_dt(now)}#{ev.alert_kind}",
            trip_id=trip_id,
            at=now,
            kind=ev.alert_kind,
            subject=subject,
            message=message,
            p_miss=round(ev.p_miss, 3),
            confident=ev.arrival.confident,
            delivered=deliver,
            sms=format_sms(trip, ev, ev.alert_kind),
        )
        if repo.add_alert(alert):  # idempotent: a duplicate event will not alert twice
            trip.last_alerts[ev.alert_kind] = fmt_dt(now)
            if ev.alert_kind in (AlertKind.AT_RISK, AlertKind.LIKELY_MISSED):
                trip.risk_alert_active = True
            elif ev.alert_kind in (AlertKind.ALL_CLEAR, AlertKind.CONNECTED):
                trip.risk_alert_active = False
            if deliver:
                _deliver(svc, trip, ev, ev.alert_kind, subject, message, now, alert.sms)
                trip.pending_alert = None
            elif ev.alert_kind in SLEEP_HOLDS:
                trip.pending_alert = {"kind": ev.alert_kind, "at": fmt_dt(now), "wake_at": fmt_dt(wake)}
    elif trip.pending_alert and not sleeping:
        # Wake-up: one message with the picture as it is now (nothing, if the risk went away overnight).
        held = trip.pending_alert
        trip.pending_alert = None
        if ev.state in (State.AT_RISK, State.LIKELY_MISSED):
            subject, message = format_alert(trip, ev, kind=ev.state, station=station)
            subject = t(trip.lang, "body.wake_subject", subject=subject)
            message = t(trip.lang, "body.wake_note", time=hhmm(parse_dt(held['at']))) + f"\n\n{message}"
            sms = format_sms(trip, ev, ev.state, wake=True)
            repo.add_alert(
                Alert(f"{trip_id}#{fmt_dt(now)}#WAKE", trip_id, now, ev.state, subject, message,
                      round(ev.p_miss, 3), ev.arrival.confident, sms=sms)
            )
            _deliver(svc, trip, ev, ev.state, subject, message, now, sms)
            ev.decision = f"Wake-up alert sent: {ev.state} at {ev.p_miss * 100:.0f}% (held overnight by sleep mode)"
        else:
            ev.decision += " · overnight alert dropped: the risk went away while you slept"
    repo.add_snapshot(trip_id, ev.snapshot())
    repo.save_trip_meta(trip)
    if ev.state in State.TERMINAL:
        svc.scheduler.cancel_trip_checks(trip_id)
    return ev


SLEEP_HOLDS = (AlertKind.AT_RISK, AlertKind.LIKELY_MISSED, AlertKind.ALL_CLEAR)
SLEEP_WAKE_BEFORE_MIN = 90


def wake_time(trip: Trip) -> datetime:
    """Sleep mode holds alerts until this long before the connection: enough time to act."""
    return trip.leg2.sched_dep - timedelta(minutes=SLEEP_WAKE_BEFORE_MIN)


def _deliver(svc: Services, trip: Trip, ev: engine.Evaluation, kind: str, subject: str, message: str,
             now: datetime, sms: str = "") -> None:
    if kind in (AlertKind.AT_RISK, AlertKind.LIKELY_MISSED):
        trip.told_risk = True
    elif kind in (AlertKind.ALL_CLEAR, AlertKind.CONNECTED, AlertKind.MISSED):
        trip.told_risk = False
    svc.bus.publish(
        CONNECTION_RISK_CHANGED,
        {
            "trip_id": trip.trip_id,
            "kind": kind,
            "state": ev.state,
            "p_miss": round(ev.p_miss, 3),
            "subject": subject,
            "message": message,
            "sms": sms,
            "at": fmt_dt(now),
        },
    )


def trip_fog(svc: Services, trip: Trip) -> FogForecast | None:
    """Fog forecast at the interchange around leg 1's arrival: simulated for demo trips, Open-Meteo for live."""
    if trip.mode == "demo":
        vis = DEMO_VISIBILITY.get(trip.scenario or "")
        return simulated_forecast(vis, fmt_dt(trip.leg1.sched_arr)[:16]) if vis is not None else None
    return svc.weather.forecast(timetable_for(svc, trip.source).station(trip.interchange), trip.leg1.sched_arr)


def format_alert(
    trip: Trip, ev: engine.Evaluation, kind: str | None = None, station: Station | None = None
) -> tuple[str, str]:
    kind = kind or ev.alert_kind
    lang = trip.lang
    route = f"{trip.leg1.train_no} → {trip.leg2.train_no} at {trip.interchange}"
    subject = t(lang, f"subj.{kind}", pct=f"{ev.p_miss * 100:.0f}%", route=route)
    lines = [ev.headline + ("।" if lang == "hi" else "."), "", *ev.explanation]
    to = trip.leg2.to_code
    if ev.destination_eta and kind != AlertKind.MISSED:
        lines.append(t(lang, "body.dest_eta", to=to, time=hhmm(ev.destination_eta)))
    if ev.alternatives:
        lines += ["", t(lang, "body.options")]
        for a in ev.alternatives:
            pf = t(lang, "body.pf", pf=a["dep_platform"]) if a.get("dep_platform") else ""
            lines.append(t(lang, "body.option", train=a["train_no"], name=a["train_name"], dep=a["sched_dep"][11:16],
                           pf=pf, to=to, arr=a["sched_arr"][11:16], later=a["later_by_min"],
                           p=f"{a['p_miss'] * 100:.0f}"))
    if kind in (AlertKind.AT_RISK, AlertKind.LIKELY_MISSED, AlertKind.MISSED) and ev.alternatives:
        lines += ["", t(lang, "body.actions")]
    if trip.mobility == "assisted" and station and station.access and kind != AlertKind.CONNECTED:
        acc = station.access
        note = acc.get("note_hi" if lang == "hi" else "note_en", "")
        lines += ["", t(lang, "body.access", station=station_name(station, lang), note=note)]
        lines += [f"  • {line}" for line in acc.get(lang_or_default(lang), acc.get("en", []))]
    if trip.mode == "demo":
        lines += ["", t(lang, "body.demo")]
    return subject, "\n".join(lines)


def format_sms(trip: Trip, ev: engine.Evaluation, kind: str, wake: bool = False) -> str:
    """The alert as one short text: plain GSM characters and at most 160 in English; Hindi needs Unicode,
    so it is kept to two SMS segments (at most 134 characters)."""
    lang = trip.lang
    l1, l2, st = trip.leg1, trip.leg2, trip.interchange
    conn = t(lang, "sms.conn", train=l2.train_no, time=hhmm(l2.sched_dep), st=st)
    late = t(lang, "sms.late", train=l1.train_no, d=f"{ev.arrival.delay_min:.0f}")
    alt = ev.alternatives[0] if ev.alternatives else None
    nxt = t(lang, "sms.next", train=alt["train_no"], dep=alt["sched_dep"][11:16], to=l2.to_code,
            arr=alt["sched_arr"][11:16]) if alt else ""
    eta = t(lang, "sms.eta", to=l2.to_code, time=hhmm(ev.destination_eta)) if ev.destination_eta else ""
    text = t(lang, f"sms.{kind}", conn=conn, late=late, pct=f"{ev.p_miss * 100:.0f}%", next=nxt, eta=eta,
             train=l2.train_no, st=st)
    if wake:
        text = t(lang, "sms.wake") + text
    text = text.replace("→", ">").replace("–", "-")
    limit = SMS_LIMIT[lang_or_default(lang)]
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


# ---- demo simulator -----------------------------------------------------------------------------


def _buffer(svc: Services, trip: Trip) -> float:
    st = timetable_for(svc, trip.source).station(trip.interchange)
    gap = minutes_between(trip.leg1.sched_arr, trip.leg2.sched_dep)
    return max(10.0, gap - st.transfer_typical)


def _new_sim(svc: Services, trip: Trip) -> dict[str, Any]:
    duration = minutes_between(trip.leg1.sched_dep, trip.leg1.sched_arr)
    start = max(SIM_START_T, -int(duration // SIM_STEP_MIN) * SIM_STEP_MIN)
    return {
        "scenario": trip.scenario,
        "t": start,
        "start_t": start,
        "step_min": SIM_STEP_MIN,
        "buffer_min": round(_buffer(svc, trip), 1),
        "arrived": False,
        "done": False,
        "now": fmt_dt(add_minutes(trip.leg1.sched_arr, start)),
    }


def _emit_window(svc: Services, trip: Trip, sim: dict[str, Any], t0: float, t1: float) -> None:
    """Publish the scenario's reports with t0 < t <= t1 (minutes from leg 1 scheduled arrival)."""
    scenario = SCENARIOS[sim["scenario"]]
    b = sim["buffer_min"]
    arr = trip.leg1.sched_arr
    arrival_t = scenario.final_factor * b
    reports = [
        Observation(
            feed_key=trip.leg1.feed_key,
            reported_at=add_minutes(arr, pt.t),
            delay_min=round(pt.factor * b),
            source=pt.source,
        )
        for pt in scenario.points
        if t0 < pt.t <= t1 and pt.t < arrival_t
    ]
    if not sim["arrived"] and t0 < arrival_t <= t1:
        reports.append(
            Observation(
                feed_key=trip.leg1.feed_key,
                reported_at=add_minutes(arr, arrival_t),
                delay_min=round(arrival_t),
                source="station board",
                station=trip.interchange,
                arrived=True,
            )
        )
        sim["arrived"] = True
    for obs in sorted(reports, key=lambda o: o.reported_at):
        record_observation(svc, obs)


def _start_sim(svc: Services, trip: Trip) -> dict[str, Any]:
    sim = _new_sim(svc, trip)
    _emit_window(svc, trip, sim, float("-inf"), sim["t"])  # reports already "out there" at start
    svc.repo.save_sim(trip.trip_id, sim)
    svc.bus.publish(TRIP_CHECK_DUE, {"trip_id": trip.trip_id, "now": sim["now"]})
    return sim


def sim_step(svc: Services, trip_id: str, steps: int = 1) -> dict[str, Any]:
    repo = svc.repo
    trip = repo.get_trip(trip_id)
    if not trip or trip.mode != "demo":
        raise ServiceError("Demo trip not found", 404)
    sim = repo.get_sim(trip_id)
    if sim is None:
        raise ServiceError("Simulator state missing; reset the demo", 409)
    arr = trip.leg1.sched_arr
    arrival_t = SCENARIOS[sim["scenario"]].final_factor * sim["buffer_min"]
    dep2_t = minutes_between(arr, trip.leg2.sched_dep)

    for _ in range(max(1, min(steps, 100))):
        if sim["done"]:
            break
        t0, t1 = sim["t"], sim["t"] + sim["step_min"]
        _emit_window(svc, trip, sim, t0, t1)
        sim["t"] = t1
        sim["now"] = fmt_dt(add_minutes(arr, t1))
        svc.bus.publish(TRIP_CHECK_DUE, {"trip_id": trip_id, "now": sim["now"]})

        state = repo.get_trip(trip_id).state  # type: ignore[union-attr]
        if state in State.TERMINAL or t1 >= max(arrival_t, dep2_t) + 30:
            sim["done"] = True
    repo.save_sim(trip_id, sim)
    return sim


def sim_reset(svc: Services, trip_id: str, scenario: str | None = None) -> dict[str, Any]:
    repo = svc.repo
    trip = repo.get_trip(trip_id)
    if not trip or trip.mode != "demo":
        raise ServiceError("Demo trip not found", 404)
    if scenario:
        if scenario not in SCENARIOS:
            raise ServiceError(f"Unknown scenario '{scenario}'")
        trip.scenario = scenario
    repo.clear_runtime(trip_id)
    for leg in trip.legs:
        repo.delete_observations(leg.feed_key)
    trip.state = State.ON_TRACK
    trip.last_eval_at = None
    trip.last_alerts = {}
    trip.risk_alert_active = False
    repo.save_trip_meta(trip)
    return _start_sim(svc, trip)


def sim_run(svc: Services, trip_id: str) -> dict[str, Any]:
    return sim_step(svc, trip_id, steps=100)
