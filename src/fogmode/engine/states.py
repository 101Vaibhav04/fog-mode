"""Alert state machine: hysteresis, a confidence gate, a decision deadline and cooldowns."""

from __future__ import annotations

from datetime import datetime

from ..models import AlertKind, State
from ..timeutil import minutes_between, parse_dt
from .core import DEFAULT_PARAMS, Params


def risk_level(p: float, params: Params = DEFAULT_PARAMS, deadline_close: bool = False) -> int:
    if p >= params.enter_likely:
        return 3
    if p >= (params.deadline_at_risk if deadline_close else params.enter_at_risk):
        return 2
    if p >= params.enter_watch:
        return 1
    return 0


def next_state(
    prev_state: str | None,
    p: float,
    confident: bool,
    deadline_close: bool,
    params: Params = DEFAULT_PARAMS,
) -> tuple[str, bool]:
    """Return (new_state, held). `held` = we wanted to escalate but the data is not good enough yet."""
    prev = State.level(prev_state)
    exits = {1: params.exit_watch, 2: params.exit_at_risk, 3: params.exit_likely}
    raw = risk_level(p, params, deadline_close)

    if raw > prev:
        level = raw
    else:
        level = prev
        while level > 0 and p < exits[level]:
            level -= 1

    held = False
    if level > prev and level >= 2 and not confident and not deadline_close:
        level = max(prev, 1)
        held = True
    return State.LEVELS[level], held


def decide_alert(
    prev_state: str | None,
    new_state: str,
    last_alerts: dict[str, str],
    risk_alert_active: bool,
    now: datetime,
    params: Params = DEFAULT_PARAMS,
) -> str | None:
    """Which alert (if any) this transition deserves."""
    kind: str | None = None
    if new_state == State.MISSED:
        kind = AlertKind.MISSED
    elif new_state == State.CONNECTED:
        kind = AlertKind.CONNECTED if risk_alert_active else None
    elif new_state in (State.AT_RISK, State.LIKELY_MISSED) and State.level(new_state) > State.level(prev_state):
        kind = new_state
    elif new_state == State.ON_TRACK and risk_alert_active:
        kind = AlertKind.ALL_CLEAR

    if kind in (AlertKind.AT_RISK, AlertKind.LIKELY_MISSED, AlertKind.ALL_CLEAR):
        last = last_alerts.get(kind)
        if last and minutes_between(parse_dt(last), now) < params.cooldown_min:
            return None
    return kind
