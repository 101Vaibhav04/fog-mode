"""Learning from experience: how long changes really take, and which sources to trust."""

import pytest

from conftest import obs_at
from fogmode import engine, service
from fogmode.replay import DEFAULT_TRIP
from fogmode.timeutil import add_minutes


def demo(svc, scenario, **extra):
    return service.create_trip(svc, {**DEFAULT_TRIP, "scenario": scenario, **extra})


def test_traveller_change_times_are_blended_with_the_timetable(svc):
    for _ in range(3):
        t = demo(svc, "on_time")
        service.sim_step(svc, t.trip_id, 3)
        service.made_it(svc, t.trip_id, {"transfer_min": 24})
    assert service.learned_transfer(svc, "LKO", "demo") == (3, 24.0, 1.5)
    assert service.learned_transfer(svc, "LKO", "live") is None  # demo reports never touch live estimates

    view = service.trip_view(svc, demo(svc, "on_time").trip_id)
    # Prior 15 min counts like 5 reports: (5 * 15 + 3 * 24) / 8 = 18.4
    assert view["latest"]["transfer_min"] == pytest.approx(18.4, abs=0.05)
    assert any("based on 3 traveller reports" in line for line in view["latest"]["explanation"])
    assert view["learned"]["transfer"] == {"station": "LKO", "reports": 3, "mean_min": 24.0}


def test_heavy_luggage_reports_are_normalised(svc):
    t = demo(svc, "on_time", mobility="luggage")
    service.made_it(svc, t.trip_id, {"transfer_min": 26})
    assert service.learned_transfer(svc, "LKO", "demo")[1] == pytest.approx(20.0)


def test_sources_are_scored_when_the_train_arrives(svc):
    t = demo(svc, "conflicting")
    service.sim_run(svc, t.trip_id)
    stats = {s["source"]: s for s in service.source_stats(svc, "demo")}
    # In this story the crowd reports of a big delay were right and the station board lagged behind.
    assert stats["crowd report"]["right"] == stats["crowd report"]["reports"] == 3
    assert stats["station board"]["right"] < stats["station board"]["reports"]
    assert service.source_stats(svc, "live") == []

    # Re-running the same demo does not score the same reports twice.
    service.sim_reset(svc, t.trip_id)
    service.sim_run(svc, t.trip_id)
    assert {s["source"]: s["reports"] for s in service.source_stats(svc, "demo")}["crowd report"] == 3


def test_learned_trust_shifts_a_conflict_towards_the_reliable_source(svc):
    def conflict_snapshots(trip_id):
        return [s for s in svc.repo.snapshots(trip_id) if s["conflicting"]]

    first = demo(svc, "conflicting")
    service.sim_run(svc, first.trip_id)
    second = demo(svc, "conflicting")
    service.sim_run(svc, second.trip_id)

    before, after = conflict_snapshots(first.trip_id), conflict_snapshots(second.trip_id)
    assert before and len(before) == len(after)
    # The crowd reports proved right last time, so the same disagreement now looks riskier ...
    assert all(b["p_miss"] < a["p_miss"] for b, a in zip(before, after, strict=True))
    assert any("has been right" in a["explanation"][0] for a in after)
    # ... but a disagreement still holds the alert until two reports agree.
    assert all(a["state"] == "WATCH" for a in after)


def test_engine_weights_disagreeing_reports_by_trust(legs):
    leg1, _ = legs
    obs = [obs_at(leg1, -60, 10, source="station board"), obs_at(leg1, -50, 50, source="crowd report")]
    now = add_minutes(leg1.sched_arr, -50)
    p = engine.Params(expected_growth_per_min=0.0)
    even = engine.estimate_arrival(leg1.sched_dep, leg1.sched_arr, obs, now, p)
    lean = engine.estimate_arrival(leg1.sched_dep, leg1.sched_arr, obs, now, p,
                                   trust={"station board": 0.9, "crowd report": 0.1})
    assert even.delay_min == pytest.approx(30)
    assert lean.delay_min == pytest.approx(14)
    assert lean.conflict_sources == ("station board", "crowd report")
