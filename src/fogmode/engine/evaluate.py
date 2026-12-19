"""One evaluation of a two-leg trip: estimate, decide, explain, suggest alternatives."""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from ..i18n import maybe, station_name, t
from ..models import AlertKind, FogForecast, Leg, Observation, State, Station
from ..timeutil import fmt_dt, hhmm, minutes_between
from .core import (
    DEFAULT_PARAMS,
    ArrivalEstimate,
    Params,
    TransferEstimate,
    estimate_arrival,
    estimate_transfer,
    leg2_shift,
    p_miss,
)
from .states import decide_alert, next_state

# Mobility profiles that change how early Fog Mode decides (people who need assistance need more time to act).
ASSISTED_OVERRIDES = {"enter_at_risk": 0.5, "exit_at_risk": 0.33, "deadline_window_min": 90.0}


def params_for(mobility: str, params: Params) -> Params:
    return replace(params, **ASSISTED_OVERRIDES) if mobility == "assisted" else params


@dataclass
class Evaluation:
    now: datetime
    prev_state: str
    state: str
    held: bool
    p_miss: float
    slack_min: float
    sigma_total: float
    arrival: ArrivalEstimate
    transfer: TransferEstimate
    dep2_shift_min: float
    est_arrival: datetime
    dep2_effective: datetime
    minutes_to_connection: float
    deadline_close: bool
    alert_kind: str | None
    headline: str
    explanation: list[str] = field(default_factory=list)
    alternatives: list[dict[str, Any]] = field(default_factory=list)
    decision: str = ""
    fog: FogForecast | None = None
    destination_eta: datetime | None = None  # when the booked connection reaches the final stop

    def snapshot(self) -> dict[str, Any]:
        a = self.arrival
        return {
            "at": fmt_dt(self.now),
            "state": self.state,
            "prev_state": self.prev_state,
            "held": self.held,
            "p_miss": round(self.p_miss, 4),
            "slack_min": round(self.slack_min, 1),
            "sigma_min": round(self.sigma_total, 1),
            "delay_est_min": round(a.delay_min, 1),
            "arrival_sigma_min": round(a.sigma_min, 1),
            "last_reported_delay": a.last_reported_delay,
            "staleness_min": None if a.staleness_min is None else round(a.staleness_min, 1),
            "confident": a.confident,
            "conflicting": a.conflicting,
            "arrived": a.arrived,
            "transfer_min": round(self.transfer.mean_min, 1),
            "transfer_range": [round(self.transfer.min_min), round(self.transfer.max_min)],
            "dep2_shift_min": round(self.dep2_shift_min, 1),
            "est_arrival": fmt_dt(self.est_arrival),
            "dep2_effective": fmt_dt(self.dep2_effective),
            "destination_eta": fmt_dt(self.destination_eta) if self.destination_eta else None,
            "minutes_to_connection": round(self.minutes_to_connection),
            "deadline_close": self.deadline_close,
            "alert_kind": self.alert_kind,
            "decision": self.decision,
            "fog": self.fog.to_dict() if self.fog else None,
            "headline": self.headline,
            "explanation": list(self.explanation),
            "alternatives": list(self.alternatives),
        }


def find_alternatives(
    candidates: list[Leg],
    booked: Leg,
    est_arrival: datetime,
    arrival_sigma: float,
    station: Station,
    arr_platform: str | None,
    mobility: str,
    params: Params = DEFAULT_PARAMS,
) -> list[dict[str, Any]]:
    out = []
    for c in sorted(candidates, key=lambda leg: leg.sched_dep):
        if c.train_no == booked.train_no and c.date == booked.date:
            continue
        tr = estimate_transfer(station, arr_platform, c.dep_platform, mobility, params)
        slack = minutes_between(est_arrival, c.sched_dep) - tr.mean_min
        p = p_miss(slack, math.hypot(arrival_sigma, tr.sigma_min))
        if p > params.alt_max_p_miss:
            continue
        out.append(
            {
                "train_no": c.train_no,
                "train_name": c.train_name,
                "from_code": c.from_code,
                "to_code": c.to_code,
                "date": c.date,
                "sched_dep": fmt_dt(c.sched_dep),
                "sched_arr": fmt_dt(c.sched_arr),
                "dep_platform": c.dep_platform,
                "later_by_min": round(minutes_between(booked.sched_arr, c.sched_arr)),
                "buffer_min": round(slack),
                "p_miss": round(p, 3),
            }
        )
        if len(out) >= params.alt_max:
            break
    return out


def evaluate(
    *,
    leg1: Leg,
    leg2: Leg,
    obs1: list[Observation],
    obs2: list[Observation],
    station: Station,
    mobility: str,
    prev_state: str,
    last_alerts: dict[str, str],
    risk_alert_active: bool,
    candidates: list[Leg],
    now: datetime,
    params: Params = DEFAULT_PARAMS,
    fog: FogForecast | None = None,
    trust: dict[str, float] | None = None,
    learned_transfer: tuple[int, float, float] | None = None,
    lang: str = "en",
) -> Evaluation:
    params = params_for(mobility, params)
    arr = estimate_arrival(leg1.sched_dep, leg1.sched_arr, obs1, now, params, fog.severity if fog else None, trust)
    tr = estimate_transfer(station, leg1.arr_platform, leg2.dep_platform, mobility, params, learned_transfer)
    shift = leg2_shift(obs2, now, params)

    est_arrival = leg1.sched_arr + timedelta(minutes=arr.delay_min)
    dep2 = leg2.sched_dep + timedelta(minutes=shift)
    slack = minutes_between(est_arrival, dep2) - tr.mean_min
    sigma_total = math.hypot(arr.sigma_min, tr.sigma_min)
    p = p_miss(slack, sigma_total)
    to_conn = minutes_between(now, dep2)
    deadline_close = to_conn <= params.deadline_window_min

    held = False
    if arr.arrived or now >= dep2:
        state = State.MISSED if p >= 0.5 else State.CONNECTED
    else:
        state, held = next_state(prev_state, p, arr.confident, deadline_close, params)

    alert = decide_alert(prev_state, state, last_alerts, risk_alert_active, now, params)
    suppressed = alert is None and decide_alert(prev_state, state, {}, risk_alert_active, now, params)

    alts: list[dict[str, Any]] = []
    if state not in (State.ON_TRACK, State.CONNECTED):
        alts = find_alternatives(
            candidates, leg2, est_arrival, arr.sigma_min, station, leg1.arr_platform, mobility, params
        )

    ev = Evaluation(
        now=now,
        prev_state=prev_state,
        state=state,
        held=held,
        p_miss=p,
        slack_min=slack,
        sigma_total=sigma_total,
        arrival=arr,
        transfer=tr,
        dep2_shift_min=shift,
        est_arrival=est_arrival,
        dep2_effective=dep2,
        minutes_to_connection=to_conn,
        deadline_close=deadline_close,
        alert_kind=alert,
        headline=t(lang, f"head.{state}"),
        alternatives=alts,
        fog=fog,
        destination_eta=leg2.sched_arr + timedelta(minutes=shift),
    )
    ev.explanation = explain(ev, leg1, leg2, station, mobility, params, lang)
    ev.decision = decision_reason(ev, suppressed or None, params)
    return ev


def decision_reason(ev: Evaluation, suppressed: str | None, params: Params) -> str:
    """One line saying what this check decided and why (the decision timeline)."""
    a = ev.arrival
    pct = f"{ev.p_miss * 100:.0f}%"
    quality = ""
    if a.conflicting:
        quality = " · reports disagree"
    elif a.staleness_min is not None and a.staleness_min > params.fresh_min and not a.arrived:
        quality = f" · last update {a.staleness_min:.0f} min old"
    elif a.running_without_data:
        quality = " · no running status yet"

    if ev.alert_kind:
        if ev.state in State.TERMINAL:
            return f"Alert sent: {ev.alert_kind} (journey outcome)"
        why = "fresh data" if a.confident else "decision deadline reached despite patchy data"
        return f"Alert sent: {ev.alert_kind} at {pct} ({why})"
    if suppressed:
        return f"Suppressed {suppressed}: the same alert went out less than {params.cooldown_min:.0f} min ago"
    if ev.held:
        cause = quality[3:] if quality else "only one unconfirmed report"
        return f"Held at {pct}: {cause}; waiting for confirmation or the decision deadline"
    if ev.state != ev.prev_state:
        if ev.state in State.TERMINAL:
            return f"Journey outcome: {ev.state}"
        if State.level(ev.state) > State.level(ev.prev_state):
            return f"Raised to {ev.state} at {pct} (shown in the app; no alert at this level){quality}"
        return f"Lowered to {ev.state} at {pct}{quality}"
    return f"No change: {ev.state} at {pct}{quality}"


def explain(
    ev: Evaluation, leg1: Leg, leg2: Leg, station: Station, mobility: str, params: Params, lang: str = "en"
) -> list[str]:
    a, tr = ev.arrival, ev.transfer
    st = station_name(station, lang)
    lines: list[str] = []

    def add(key: str, **kw: object) -> None:
        lines.append(t(lang, key, **kw))

    def src(name: str) -> str:
        return maybe(lang, f"source.{name}", name)

    if a.arrived:
        add("arrived", train=leg1.train_no, station=st, late=_late(a.delay_min, lang))
    elif a.not_departed:
        add("not_departed", train=leg1.train_no)
    elif a.running_without_data:
        add("no_data", train=leg1.train_no, d=f"{a.delay_min:.0f}")
    elif a.conflicting:
        x, y = a.conflict_values
        (s1, s2), (t1, t2) = a.conflict_sources, a.conflict_trust
        used = f"{(t1 * x + t2 * y) / (t1 + t2):.0f}"
        if abs(t1 - t2) < 0.05:
            add("conflict.even", x=f"{x:.0f}", y=f"{y:.0f}", used=used)
        else:
            add("conflict.trust", s1=src(s1), s2=src(s2), x=f"{x:.0f}", y=f"{y:.0f}",
                t1=f"{t1 * 100:.0f}", t2=f"{t2 * 100:.0f}", used=used)
    else:
        add("late_now", train=leg1.train_no, d=f"{a.last_reported_delay:.0f}", age=f"{a.staleness_min:.0f}")

    if a.overdue:
        add("overdue", due=hhmm(leg1.sched_arr), d=f"{a.delay_min:.0f}")
    if not a.arrived:
        if a.staleness_min is not None and a.staleness_min > params.blackout_after_min and a.extrapolated_min >= 1:
            add("blackout", age=f"{a.staleness_min:.0f}", d=f"{a.extrapolated_min:.0f}")
        if a.trend_min >= 1:
            add("trend", rate=f"{a.drift * 60:.0f}", d=f"{a.trend_min:.0f}")
        fog = ev.fog
        if fog is not None:
            if fog.visibility_m is not None:
                vis = t(lang, "fog.vis", m=f"{fog.visibility_m:.0f}")
            else:
                vis = t(lang, "fog.novis")
            if fog.for_time:
                where = t(lang, "fog.where_time", station=st, time=fog.for_time[11:16])
            else:
                where = t(lang, "fog.where", station=st)
            effect = "dense" if fog.severity >= 0.5 else "mist" if fog.severity > 0 else "clear"
            add("fog", where=where, label=maybe(lang, f"fog.label.{fog.label}", fog.label), vis=vis,
                source=maybe(lang, f"fog.source.{fog.source}", fog.source), effect=t(lang, f"fog.effect.{effect}"))
        if a.growth_min >= 1:
            add("growth", d=f"{a.growth_min:.0f}")
        add("est_arrival", station=st, time=hhmm(ev.est_arrival), s=f"{a.sigma_min:.0f}")

    learned = ""
    if tr.reports:
        learned = t(lang, "learned.one") if tr.reports == 1 else t(lang, "learned.many", n=tr.reports)
    rng = t(lang, "range", lo=f"{tr.min_min:.0f}", hi=f"{tr.max_min:.0f}") + learned
    if tr.same_platform:
        add("pf.same", pf=leg1.arr_platform, m=f"{tr.mean_min:.0f}")
    elif tr.platform_known:
        add("pf.known", a=leg1.arr_platform, b=leg2.dep_platform, station=st, m=f"{tr.mean_min:.0f}", rng=rng)
    else:
        add("pf.unknown", m=f"{tr.mean_min:.0f}", station=st, rng=rng)
    if tr.factor > 1:
        add("mobility", profile=maybe(lang, f"mobility.{mobility}", mobility), f=f"{tr.factor:g}")
    if mobility == "assisted" and ev.state not in State.TERMINAL:
        add("assisted.early", p=f"{params.enter_at_risk * 100:.0f}", m=f"{params.deadline_window_min:.0f}")

    conn = t(lang, "conn", train=leg2.train_no, time=hhmm(ev.dep2_effective))
    if ev.dep2_shift_min > 0:
        conn += t(lang, "conn.late", d=f"{ev.dep2_shift_min:.0f}")
    add("buffer", conn=conn, m=f"{ev.slack_min:.0f}")
    if ev.state not in State.TERMINAL:
        add("chance", p=f"{ev.p_miss * 100:.0f}")

    if ev.held:
        add("held", m=f"{params.deadline_window_min:.0f}")
    if ev.alert_kind in (AlertKind.AT_RISK, AlertKind.LIKELY_MISSED) and not a.confident:
        add("patchy_warn", m=f"{ev.minutes_to_connection:.0f}")

    if ev.state not in (State.ON_TRACK, State.CONNECTED):
        if ev.alternatives:
            alt = ev.alternatives[0]
            add("next", train=alt["train_no"], name=alt["train_name"], dep=alt["sched_dep"][11:16], to=leg2.to_code,
                arr=alt["sched_arr"][11:16], later=later_text(alt["later_by_min"], lang),
                p=f"{alt['p_miss'] * 100:.0f}")
        else:
            add("no_alt", to=leg2.to_code, h=f"{params.alt_horizon_h:.0f}")
    return lines


def later_text(minutes: float, lang: str = "en") -> str:
    if minutes <= 0:
        return t(lang, "later.none")
    h, m = divmod(int(round(minutes)), 60)
    return t(lang, "later.hm", h=h, m=f"{m:02d}") if h else t(lang, "later.m", m=m)


def _late(delay: float, lang: str = "en") -> str:
    if delay <= 0.5:
        return t(lang, "late.on_time")
    return t(lang, "late.min", m=f"{delay:.0f}")
