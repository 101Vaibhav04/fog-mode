"""End-to-end scenario tests: trip -> simulator -> event bus -> evaluator -> notifier.

These pin down WHEN alerts fire, which is the core of the problem.
"""

import pytest

from fogmode.replay import run
from fogmode.timeutil import minutes_between, parse_dt


def kinds(view):
    return [a["kind"] for a in view["alerts"]]


def alert_time(view, kind):
    return next(parse_dt(a["at"]) for a in view["alerts"] if a["kind"] == kind)


def minutes_before_connection(view, kind):
    dep2 = parse_dt(view["trip"]["legs"][1]["sched_dep"])
    return minutes_between(alert_time(view, kind), dep2)


def test_on_time_sends_nothing():
    view = run("on_time", quiet=True)
    assert view["trip"]["state"] == "CONNECTED"
    assert kinds(view) == []
    assert view["inbox"] == []


def test_creeping_delay_gives_early_heads_up():
    view = run("creeping_delay", quiet=True)
    assert kinds(view) == ["AT_RISK", "LIKELY_MISSED", "MISSED"]
    assert minutes_before_connection(view, "AT_RISK") >= 120  # a real heads-up, not a last-minute one
    at_risk = next(a for a in view["alerts"] if a["kind"] == "AT_RISK")
    assert at_risk["confident"]
    assert "Next option" in at_risk["message"]


def test_blackout_is_held_then_alerts_inside_decision_window():
    view = run("blackout", quiet=True)
    assert kinds(view) == ["AT_RISK", "MISSED"]
    held = [h for h in view["history"] if h["state"] == "WATCH" and not h["confident"]]
    assert len(held) >= 5  # many evaluations where risk was high but data stale
    alert = next(a for a in view["alerts"] if a["kind"] == "AT_RISK")
    assert not alert["confident"]
    assert 0 < minutes_before_connection(view, "AT_RISK") <= 60
    assert "patchy" in alert["message"]


def test_sudden_jump_waits_for_confirmation():
    view = run("sudden_jump", quiet=True)
    first_alert = view["alerts"][0]
    jump_time = min(
        parse_dt(o["reported_at"]) for o in view["observations"] if o["delay_min"] > 50 and not o["arrived"]
    )
    # No alert on the single unconfirmed jump; alert on the confirming report 20 min later.
    assert minutes_between(jump_time, parse_dt(first_alert["at"])) == pytest.approx(20)
    assert first_alert["confident"]


def test_conflicting_reports_hold_until_sources_agree():
    view = run("conflicting", quiet=True)
    first_alert = view["alerts"][0]
    conflicts_end = parse_dt("2026-12-21T05:30:00+05:30")  # first pair of agreeing reports
    assert parse_dt(first_alert["at"]) >= conflicts_end
    assert all(not h["alert_kind"] for h in view["history"] if parse_dt(h["at"]) < conflicts_end)


def test_recovery_sends_one_all_clear():
    view = run("recovery", quiet=True)
    assert kinds(view)[0] == "AT_RISK" and kinds(view)[-1] == "ALL_CLEAR"
    assert kinds(view).count("ALL_CLEAR") == 1
    assert view["trip"]["state"] == "CONNECTED"


@pytest.mark.parametrize("scenario", ["on_time", "creeping_delay", "blackout", "sudden_jump",
                                      "conflicting", "recovery"])
def test_every_alert_is_delivered_exactly_once(scenario):
    view = run(scenario, quiet=True)
    assert len(view["inbox"]) == len(view["alerts"])
    assert len({a["kind"] for a in view["alerts"]}) == len(view["alerts"])


def test_scenarios_scale_to_other_corridor():
    trip = {"from": "NDLS", "via": "CNB", "to": "PRYJ", "date": "2026-12-20", "leg1_train": "94311",
            "leg2_train": "95407", "mode": "demo"}  # arr 05:40, connection 08:05 (big buffer)
    assert kinds(run("on_time", trip, quiet=True)) == []
    assert "AT_RISK" in kinds(run("creeping_delay", trip, quiet=True))


def test_decision_timeline_explains_every_check():
    blackout = run("blackout", quiet=True)
    assert all(h["decision"] for h in blackout["history"])
    assert any("Held" in h["decision"] and "min old" in h["decision"] for h in blackout["history"])
    assert any(h["decision"].startswith("Alert sent: AT_RISK") and "despite patchy data" in h["decision"]
               for h in blackout["history"])
    conflicting = run("conflicting", quiet=True)
    assert any("reports disagree" in h["decision"] for h in conflicting["history"])
