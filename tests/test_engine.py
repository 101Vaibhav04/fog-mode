"""Unit tests for the pure decision engine."""

from dataclasses import replace

import pytest

from conftest import obs_at
from fogmode.engine import (
    DEFAULT_PARAMS,
    decide_alert,
    estimate_arrival,
    estimate_transfer,
    evaluate,
    leg2_shift,
    next_state,
    p_miss,
)
from fogmode.models import AlertKind, State
from fogmode.timeutil import add_minutes, fmt_dt


def at(leg, t):
    return add_minutes(leg.sched_arr, t)


# Rule-level tests switch off the winter growth prior so each rule is checked on its own.
NO_GROWTH = replace(DEFAULT_PARAMS, expected_growth_per_min=0.0)


# ---- arrival estimate --------------------------------------------------------------------------


def test_fresh_report_is_trusted(legs):
    leg1, _ = legs
    est = estimate_arrival(leg1.sched_dep, leg1.sched_arr, [obs_at(leg1, -60, 20)], at(leg1, -55), NO_GROWTH)
    assert est.confident
    assert est.delay_min == pytest.approx(20)
    assert est.staleness_min == pytest.approx(5)


def test_stale_report_widens_uncertainty_and_assumes_fog(legs):
    leg1, _ = legs
    reports = [obs_at(leg1, -120, 20)]
    fresh = estimate_arrival(leg1.sched_dep, leg1.sched_arr, reports, at(leg1, -115))
    stale = estimate_arrival(leg1.sched_dep, leg1.sched_arr, reports, at(leg1, -60))
    assert not stale.confident
    assert stale.sigma_min > fresh.sigma_min + 15
    assert stale.delay_min > 20  # fog prior during a 60-minute blackout
    assert stale.extrapolated_min == pytest.approx(60 * DEFAULT_PARAMS.fog_prior_rate)


def test_growing_delay_is_projected_forward(legs):
    leg1, _ = legs
    reports = [obs_at(leg1, -120, 10), obs_at(leg1, -100, 20), obs_at(leg1, -80, 30)]
    est = estimate_arrival(leg1.sched_dep, leg1.sched_arr, reports, at(leg1, -80))
    assert est.drift == pytest.approx(0.5)
    assert est.trend_min > 5
    assert est.delay_min > 30


def test_disagreeing_reports_are_not_confident(legs):
    leg1, _ = legs
    reports = [obs_at(leg1, -70, 10), obs_at(leg1, -60, 50, source="crowd report")]
    est = estimate_arrival(leg1.sched_dep, leg1.sched_arr, reports, at(leg1, -60), NO_GROWTH)
    assert est.conflicting and not est.confident
    assert est.delay_min == pytest.approx(30)


def test_confirmed_jump_is_confident_and_not_a_steep_trend(legs):
    leg1, _ = legs
    reports = [obs_at(leg1, -90, 5), obs_at(leg1, -60, 5), obs_at(leg1, -50, 70), obs_at(leg1, -30, 70)]
    est = estimate_arrival(leg1.sched_dep, leg1.sched_arr, reports, at(leg1, -30), NO_GROWTH)
    assert est.confident and not est.conflicting
    assert est.drift == 0.0
    assert est.delay_min == pytest.approx(70)


def test_overdue_train_is_at_least_that_late(legs):
    leg1, _ = legs
    est = estimate_arrival(leg1.sched_dep, leg1.sched_arr, [obs_at(leg1, -30, 5)], at(leg1, 40))
    assert est.overdue
    assert est.delay_min >= 40


def test_arrival_report_is_final(legs):
    leg1, _ = legs
    reports = [obs_at(leg1, -30, 5), obs_at(leg1, 12, 12, arrived=True)]
    est = estimate_arrival(leg1.sched_dep, leg1.sched_arr, reports, at(leg1, 20))
    assert est.arrived and est.sigma_min == 0 and est.delay_min == 12


def test_future_reports_are_ignored(legs):
    leg1, _ = legs
    est = estimate_arrival(leg1.sched_dep, leg1.sched_arr, [obs_at(leg1, -10, 90)], at(leg1, -60))
    assert est.n_obs == 0


def test_not_departed_has_no_delay(legs):
    leg1, _ = legs
    est = estimate_arrival(leg1.sched_dep, leg1.sched_arr, [], add_minutes(leg1.sched_dep, -30))
    assert est.not_departed and est.delay_min == pytest.approx(est.growth_min)
    before = add_minutes(leg1.sched_dep, -30)
    assert estimate_arrival(leg1.sched_dep, leg1.sched_arr, [], before, NO_GROWTH).delay_min == 0


def test_winter_growth_prior_shrinks_as_arrival_nears(legs):
    leg1, _ = legs
    reports = [obs_at(leg1, -200, 10), obs_at(leg1, -30, 10)]
    far = estimate_arrival(leg1.sched_dep, leg1.sched_arr, reports[:1], at(leg1, -200))
    near = estimate_arrival(leg1.sched_dep, leg1.sched_arr, reports, at(leg1, -30))
    assert far.growth_min > near.growth_min > 0


# ---- transfer, leg 2, probability ----------------------------------------------------------------


def test_transfer_depends_on_platform_knowledge_and_mobility(lko):
    same = estimate_transfer(lko, "1", "1")
    known = estimate_transfer(lko, "1", "6")
    unknown = estimate_transfer(lko, None, "6")
    luggage = estimate_transfer(lko, "1", "6", "luggage")
    assert same.mean_min == 8
    assert known.mean_min == 15
    assert unknown.mean_min > known.mean_min and unknown.sigma_min > known.sigma_min
    assert luggage.mean_min == pytest.approx(15 * 1.3)


def test_leg2_delay_only_partly_counted(legs):
    _, leg2 = legs
    from conftest import Observation

    o = Observation(leg2.feed_key, add_minutes(leg2.sched_dep, -20), 20)
    assert leg2_shift([o], add_minutes(leg2.sched_dep, -10)) == pytest.approx(10)
    assert leg2_shift([o], add_minutes(leg2.sched_dep, 30)) == 0  # stale: ignore


def test_p_miss_basics():
    assert p_miss(0, 10) == pytest.approx(0.5)
    assert p_miss(20, 10) < 0.05
    assert p_miss(-20, 10) > 0.95
    assert p_miss(-1, 0) == 1.0 and p_miss(1, 0) == 0.0


# ---- state machine ------------------------------------------------------------------------------


def test_hysteresis_prevents_flapping():
    assert next_state(State.ON_TRACK, 0.62, True, False) == (State.AT_RISK, False)
    # Falls back below the entry threshold but above the exit threshold: stays AT_RISK.
    assert next_state(State.AT_RISK, 0.5, True, False)[0] == State.AT_RISK
    assert next_state(State.AT_RISK, 0.3, True, False)[0] == State.WATCH
    assert next_state(State.AT_RISK, 0.1, True, False)[0] == State.ON_TRACK


def test_low_confidence_escalation_is_held_until_deadline():
    assert next_state(State.WATCH, 0.7, False, False) == (State.WATCH, True)
    assert next_state(State.WATCH, 0.7, False, True) == (State.AT_RISK, False)
    # Near the deadline the bar is lower, because time to act is running out.
    assert next_state(State.WATCH, 0.5, False, True)[0] == State.AT_RISK
    assert next_state(State.WATCH, 0.5, False, False)[0] == State.WATCH


def test_alerts_only_on_escalation_with_cooldown(legs):
    leg1, _ = legs
    now = leg1.sched_arr
    assert decide_alert(State.WATCH, State.AT_RISK, {}, False, now) == AlertKind.AT_RISK
    assert decide_alert(State.AT_RISK, State.AT_RISK, {}, True, now) is None
    assert decide_alert(State.AT_RISK, State.WATCH, {}, True, now) is None
    recent = {AlertKind.AT_RISK: fmt_dt(add_minutes(now, -5))}
    assert decide_alert(State.WATCH, State.AT_RISK, recent, True, now) is None
    assert decide_alert(State.WATCH, State.ON_TRACK, {}, True, now) == AlertKind.ALL_CLEAR
    assert decide_alert(State.WATCH, State.ON_TRACK, {}, False, now) is None
    assert decide_alert(State.AT_RISK, State.MISSED, {}, True, now) == AlertKind.MISSED
    assert decide_alert(State.ON_TRACK, State.CONNECTED, {}, False, now) is None


# ---- full evaluation ----------------------------------------------------------------------------


def test_evaluate_explains_and_suggests_alternatives(legs, lko):
    leg1, leg2 = legs
    from fogmode.timetable import Timetable

    tt = Timetable.load()
    cands = tt.departures("LKO", "GKP", leg1.sched_arr, 10)
    ev = evaluate(
        leg1=leg1, leg2=leg2,
        obs1=[obs_at(leg1, -50, 60), obs_at(leg1, -40, 62)], obs2=[],
        station=lko, mobility="normal", prev_state=State.WATCH, last_alerts={},
        risk_alert_active=False, candidates=cands, now=at(leg1, -40),
    )
    assert ev.state == State.LIKELY_MISSED
    assert ev.alert_kind == AlertKind.LIKELY_MISSED
    assert ev.alternatives and ev.alternatives[0]["train_no"] == "93507"  # 09:15, after 07:15
    text = " ".join(ev.explanation)
    assert "62 min late" in text and "Next option: 93507" in text


def test_evaluate_terminal_states(legs, lko):
    leg1, leg2 = legs
    common = dict(leg1=leg1, leg2=leg2, obs2=[], station=lko, mobility="normal", last_alerts={},
                  candidates=[])
    made = evaluate(obs1=[obs_at(leg1, 10, 10, arrived=True)], prev_state=State.WATCH,
                    risk_alert_active=True, now=at(leg1, 15), **common)
    assert made.state == State.CONNECTED and made.alert_kind == AlertKind.CONNECTED
    missed = evaluate(obs1=[obs_at(leg1, 60, 60, arrived=True)], prev_state=State.AT_RISK,
                      risk_alert_active=True, now=at(leg1, 60), **common)
    assert missed.state == State.MISSED and missed.alert_kind == AlertKind.MISSED
