"""One evaluation of a two-leg trip: estimate, decide, explain, suggest alternatives."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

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

HEADLINES = {
    State.ON_TRACK: "Connection looks safe",
    State.WATCH: "Watching: the delay is eating into your buffer",
    State.AT_RISK: "Connection at risk",
    State.LIKELY_MISSED: "You will probably miss your connection",
    State.MISSED: "Connection missed",
    State.CONNECTED: "Connection made",
}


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
) -> Evaluation:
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
        headline=HEADLINES[state],
        alternatives=alts,
        fog=fog,
        destination_eta=leg2.sched_arr + timedelta(minutes=shift),
    )
    ev.explanation = explain(ev, leg1, leg2, station, mobility, params)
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


def explain(ev: Evaluation, leg1: Leg, leg2: Leg, station: Station, mobility: str, params: Params) -> list[str]:
    a, tr = ev.arrival, ev.transfer
    lines: list[str] = []

    if a.arrived:
        lines.append(f"Train {leg1.train_no} reached {station.name} {_late(a.delay_min)}.")
    elif a.not_departed:
        lines.append(f"Train {leg1.train_no} has not left yet; no delay reported so far.")
    elif a.running_without_data:
        lines.append(
            f"No running status for train {leg1.train_no} yet. In fog we assume it is losing time "
            f"(about {a.delay_min:.0f} min so far)."
        )
    elif a.conflicting:
        x, y = a.conflict_values
        (s1, s2), (t1, t2) = a.conflict_sources, a.conflict_trust
        used = (t1 * x + t2 * y) / (t1 + t2)
        if abs(t1 - t2) < 0.05:
            lines.append(
                f"Reports disagree ({x:.0f} vs {y:.0f} min late). Using {used:.0f} min until one is confirmed."
            )
        else:
            lines.append(
                f"Reports disagree ({s1}: {x:.0f} min, {s2}: {y:.0f} min late). The {s1} has been right "
                f"{t1 * 100:.0f}% of the time lately and the {s2} {t2 * 100:.0f}%, so we use {used:.0f} min "
                "until one is confirmed."
            )
    else:
        lines.append(
            f"Train {leg1.train_no} is {a.last_reported_delay:.0f} min late "
            f"(last update {a.staleness_min:.0f} min ago)."
        )

    if a.overdue:
        lines.append(
            f"It was due at {hhmm(leg1.sched_arr)} and has not been reported as arrived, "
            f"so it is at least {a.delay_min:.0f} min late."
        )
    if not a.arrived:
        if a.staleness_min is not None and a.staleness_min > params.blackout_after_min and a.extrapolated_min >= 1:
            lines.append(
                f"No update for {a.staleness_min:.0f} min, so we assume the fog has added "
                f"about {a.extrapolated_min:.0f} min more."
            )
        if a.trend_min >= 1:
            lines.append(
                f"The delay is growing (about {a.drift * 60:.0f} min per hour), "
                f"so we project {a.trend_min:.0f} min more."
            )
        fog = ev.fog
        if fog is not None:
            vis = f"visibility about {fog.visibility_m:.0f} m" if fog.visibility_m is not None else "no visibility data"
            where = f"near {station.name} around {fog.for_time[11:16]}" if fog.for_time else f"near {station.name}"
            if fog.severity >= 0.5:
                effect = "so we expect the delay to keep growing faster than usual"
            elif fog.severity > 0:
                effect = "so we expect delays to build about as usual"
            else:
                effect = "so we expect delays to build less than on a usual winter night"
            lines.append(f"Fog forecast {where}: {fog.label} ({vis}, {fog.source}), {effect}.")
        if a.growth_min >= 1:
            lines.append(
                f"On winter nights delays usually keep building, so we allow about {a.growth_min:.0f} min more "
                "before arrival."
            )
        lines.append(
            f"Estimated arrival at {station.name}: {hhmm(ev.est_arrival)} (± {a.sigma_min:.0f} min)."
        )

    learned = f", based on {tr.reports} traveller report{'s' if tr.reports != 1 else ''} here" if tr.reports else ""
    rng = f"{tr.min_min:.0f}–{tr.max_min:.0f} min{learned}"
    if tr.same_platform:
        lines.append(f"Both trains use platform {leg1.arr_platform}, so changing takes about {tr.mean_min:.0f} min.")
    elif tr.platform_known:
        lines.append(
            f"Platform {leg1.arr_platform} → {leg2.dep_platform} at {station.name}: "
            f"about {tr.mean_min:.0f} min to change (range {rng})."
        )
    else:
        lines.append(
            f"Platforms not announced yet, so we allow about {tr.mean_min:.0f} min to change at "
            f"{station.name} (range {rng})."
        )
    if tr.factor > 1:
        lines.append(f"Includes extra time for your '{mobility}' profile (×{tr.factor:g}).")

    conn = f"Your connection {leg2.train_no} leaves at {hhmm(ev.dep2_effective)}"
    if ev.dep2_shift_min > 0:
        conn += f" (it is reported late; we count only {ev.dep2_shift_min:.0f} min of that)"
    lines.append(f"{conn}. Buffer: about {ev.slack_min:.0f} min.")
    if ev.state not in State.TERMINAL:
        lines.append(f"Chance of missing it: {ev.p_miss * 100:.0f}%.")

    if ev.held:
        lines.append(
            "Not alerting yet because the data is patchy. We will alert once a fresh update confirms it, "
            f"or {params.deadline_window_min:.0f} min before your connection, whichever comes first."
        )
    if ev.alert_kind in (AlertKind.AT_RISK, AlertKind.LIKELY_MISSED) and not a.confident:
        lines.append(
            f"The data is patchy, but your connection leaves in {ev.minutes_to_connection:.0f} min, "
            "so we are warning you now."
        )

    if ev.state not in (State.ON_TRACK, State.CONNECTED):
        if ev.alternatives:
            alt = ev.alternatives[0]
            lines.append(
                f"Next option: {alt['train_no']} {alt['train_name']} at {alt['sched_dep'][11:16]}, "
                f"reaching {leg2.to_code} at {alt['sched_arr'][11:16]}, {_later(alt['later_by_min'])} "
                f"({alt['p_miss'] * 100:.0f}% risk)."
            )
        else:
            lines.append(f"No later train to {leg2.to_code} within {params.alt_horizon_h:.0f} h.")
    return lines


def _later(minutes: float) -> str:
    if minutes <= 0:
        return "no later than planned"
    h, m = divmod(int(round(minutes)), 60)
    return f"{h} h {m:02d} min later than planned" if h else f"{m} min later than planned"


def _late(delay: float) -> str:
    if delay <= 0.5:
        return "on time"
    return f"{delay:.0f} min late"
