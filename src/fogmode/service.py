"""Application use-cases. Handlers call these; these call the engine and the ports."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from . import engine
from .config import Services
from .events import CONNECTION_RISK_CHANGED, TRAIN_STATUS_UPDATED, TRIP_CHECK_DUE
from .models import MOBILITY_PROFILES, Alert, AlertKind, FogForecast, Observation, State, Trip
from .scenarios import SCENARIOS
from .timetable import TimetableError
from .timeutil import add_minutes, fmt_dt, minutes_between, now_ist, parse_day, parse_dt
from .weather import DEMO_VISIBILITY, simulated_forecast

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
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


def leg1_options(svc: Services, from_code: str, via: str, day: str) -> list[dict[str, Any]]:
    tt = svc.timetable
    _check_day(day)
    return [tt.make_leg(e, day, 1).to_dict() for e in tt.trains(from_code, via)]


def leg2_options(svc: Services, from_code: str, via: str, to: str, day: str, leg1_train: str) -> list[dict]:
    tt = svc.timetable
    _check_day(day)
    try:
        leg1 = tt.make_leg(tt.entry(leg1_train, from_code, via), day, 1)
        opts = tt.connection_options(leg1, to)
    except TimetableError as e:
        raise ServiceError(str(e)) from None
    return [{**o["leg"].to_dict(), "gap_min": o["gap_min"], "buffer_min": o["buffer_min"]} for o in opts]


def _check_day(day: str) -> None:
    try:
        parse_day(day)
    except (TypeError, ValueError):
        raise ServiceError("date must be YYYY-MM-DD") from None


# ---- trips ----------------------------------------------------------------------------------


def create_trip(svc: Services, body: dict[str, Any]) -> Trip:
    tt = svc.timetable
    required = ("from", "via", "to", "date", "leg1_train", "leg2_train")
    missing = [k for k in required if not body.get(k)]
    if missing:
        raise ServiceError(f"Missing fields: {', '.join(missing)}")

    mode = body.get("mode", "demo")
    if mode not in ("demo", "live"):
        raise ServiceError("mode must be 'demo' or 'live'")
    scenario = body.get("scenario") or ("creeping_delay" if mode == "demo" else None)
    if mode == "demo" and scenario not in SCENARIOS:
        raise ServiceError(f"Unknown scenario '{scenario}'")
    mobility = body.get("mobility") or "normal"
    if mobility not in MOBILITY_PROFILES:
        raise ServiceError(f"mobility must be one of {', '.join(MOBILITY_PROFILES)}")
    contact = (body.get("contact") or "").strip()
    if contact and not (EMAIL_RE.match(contact) or PHONE_RE.match(contact)):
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

    now = now_ist()
    if mode == "live" and now >= leg2.sched_dep:
        raise ServiceError("That connection has already departed. Pick a later trip, or use demo mode.")

    trip_id = uuid.uuid4().hex[:8]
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
    )
    svc.repo.save_trip(trip)
    svc.notifier.subscribe(trip_id, contact)

    if mode == "demo":
        _start_sim(svc, trip)
    else:
        svc.scheduler.schedule_trip_checks(trip_id, until=leg2.sched_dep + timedelta(minutes=30))
        svc.bus.publish(TRIP_CHECK_DUE, {"trip_id": trip_id, "now": fmt_dt(now)})
    return svc.repo.get_trip(trip_id)  # type: ignore[return-value]


def delete_trip(svc: Services, trip_id: str) -> None:
    if not svc.repo.get_trip(trip_id):
        raise ServiceError("Trip not found", 404)
    svc.scheduler.cancel_trip_checks(trip_id)
    svc.notifier.unsubscribe(trip_id)
    svc.repo.delete_trip(trip_id)


def list_trips(svc: Services, mode: str | None = None) -> list[dict[str, Any]]:
    out = []
    for trip in svc.repo.list_trips(mode):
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


def trip_view(svc: Services, trip_id: str) -> dict[str, Any]:
    repo = svc.repo
    trip = repo.get_trip(trip_id)
    if not trip:
        raise ServiceError("Trip not found", 404)
    station = svc.timetable.station(trip.interchange)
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
    return {
        "trip": trip.to_dict(),
        "interchange": station.to_dict(),
        "latest": repo.latest_snapshot(trip_id),
        "history": history,
        "observations": [o.to_dict() for o in repo.observations(trip.leg1.feed_key)],
        "leg2_observations": [o.to_dict() for o in repo.observations(trip.leg2.feed_key)],
        "alerts": repo.alerts(trip_id),
        "inbox": repo.inbox(trip_id),
        "sim": sim,
        "scenario": SCENARIOS[trip.scenario].to_dict() if trip.scenario in SCENARIOS else None,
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
    obs = Observation(
        feed_key=f"{body['train_no']}#{parse_day(body['date']).isoformat()}",
        reported_at=observed_at or (parse_dt(body["reported_at"]) if body.get("reported_at") else now_ist()),
        delay_min=delay,
        source=str(body.get("source") or "manual report")[:40],
        station=body.get("station"),
        arrived=bool(body.get("arrived")),
    )
    svc.repo.add_observation(obs)
    _publish_observation(svc, obs)
    return {"feed_key": obs.feed_key, "affected_trips": svc.repo.trip_ids_for_feed(obs.feed_key)}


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
    repo, tt, params = svc.repo, svc.timetable, svc.params
    trip = repo.get_trip(trip_id)
    if not trip or trip.state in State.TERMINAL:
        return None
    if trip.last_eval_at and now < trip.last_eval_at:
        now = trip.last_eval_at  # late / out-of-order event: never move the clock backwards

    leg1, leg2 = trip.leg1, trip.leg2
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
    )
    repo.add_snapshot(trip_id, ev.snapshot())

    trip.state = ev.state
    trip.last_eval_at = now
    if ev.alert_kind:
        subject, message = format_alert(trip, ev)
        alert = Alert(
            alert_id=f"{trip_id}#{fmt_dt(now)}#{ev.alert_kind}",
            trip_id=trip_id,
            at=now,
            kind=ev.alert_kind,
            subject=subject,
            message=message,
            p_miss=round(ev.p_miss, 3),
            confident=ev.arrival.confident,
        )
        if repo.add_alert(alert):  # idempotent: a duplicate event will not alert twice
            trip.last_alerts[ev.alert_kind] = fmt_dt(now)
            if ev.alert_kind in (AlertKind.AT_RISK, AlertKind.LIKELY_MISSED):
                trip.risk_alert_active = True
            elif ev.alert_kind in (AlertKind.ALL_CLEAR, AlertKind.CONNECTED):
                trip.risk_alert_active = False
            svc.bus.publish(
                CONNECTION_RISK_CHANGED,
                {
                    "trip_id": trip_id,
                    "kind": ev.alert_kind,
                    "state": ev.state,
                    "p_miss": round(ev.p_miss, 3),
                    "subject": subject,
                    "message": message,
                    "at": fmt_dt(now),
                },
            )
    repo.save_trip_meta(trip)
    if ev.state in State.TERMINAL:
        svc.scheduler.cancel_trip_checks(trip_id)
    return ev


def trip_fog(svc: Services, trip: Trip) -> FogForecast | None:
    """Fog forecast at the interchange around leg 1's arrival: simulated for demo trips, Open-Meteo for live."""
    if trip.mode == "demo":
        vis = DEMO_VISIBILITY.get(trip.scenario or "")
        return simulated_forecast(vis, fmt_dt(trip.leg1.sched_arr)[:16]) if vis is not None else None
    return svc.weather.forecast(svc.timetable.station(trip.interchange), trip.leg1.sched_arr)


def format_alert(trip: Trip, ev: engine.Evaluation) -> tuple[str, str]:
    route = f"{trip.leg1.train_no} → {trip.leg2.train_no} at {trip.interchange}"
    pct = f"{ev.p_miss * 100:.0f}%"
    subjects = {
        AlertKind.AT_RISK: f"Fog Mode: connection at risk ({pct}): {route}",
        AlertKind.LIKELY_MISSED: f"Fog Mode: likely to miss your connection ({pct}): {route}",
        AlertKind.ALL_CLEAR: f"Fog Mode: all clear, your connection is back on track: {route}",
        AlertKind.MISSED: f"Fog Mode: connection missed: {route}",
        AlertKind.CONNECTED: f"Fog Mode: you made it: {route}",
    }
    lines = [ev.headline + ".", "", *ev.explanation]
    if ev.alternatives:
        lines += ["", "Your options:"]
        for a in ev.alternatives:
            lines.append(
                f"  • {a['train_no']} {a['train_name']}: departs {a['sched_dep'][11:16]}"
                f"{' (pf ' + a['dep_platform'] + ')' if a.get('dep_platform') else ''}, "
                f"arrives {a['sched_arr'][11:16]}, risk {a['p_miss'] * 100:.0f}%"
            )
    if trip.mode == "demo":
        lines += ["", "(Demo trip: simulated train updates.)"]
    return subjects[ev.alert_kind], "\n".join(lines)  # type: ignore[index]


# ---- demo simulator -----------------------------------------------------------------------------


def _buffer(svc: Services, trip: Trip) -> float:
    st = svc.timetable.station(trip.interchange)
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
        svc.repo.add_observation(obs)
        _publish_observation(svc, obs)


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
