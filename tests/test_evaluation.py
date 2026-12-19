"""The scoreboard and calibration: evidence that the alert decisions are better than a naive rule."""

import random

import pytest

from fogmode.evaluation import (
    aggregate,
    calibration,
    random_night,
    run_fogmode,
    run_naive,
    scenario_night,
    score,
    scoreboard,
)
from fogmode.replay import run
from fogmode.scenarios import SCENARIOS


@pytest.mark.parametrize("key", sorted(SCENARIOS))
def test_fast_engine_loop_matches_full_pipeline(key):
    """The scoreboard's engine-only loop must send the same alerts as the real event pipeline."""
    pipeline = [a["kind"] for a in run(key, quiet=True)["alerts"]]
    fast = [k for _, k in run_fogmode(scenario_night(key)).messages]
    assert fast == pipeline


def test_naive_rule_flip_flops_on_conflicting_reports():
    night = scenario_night("conflicting")
    naive, fm = score(night, run_naive(night)), score(night, run_fogmode(night))
    assert naive["flip_flops"] >= 2 and fm["flip_flops"] == 0
    assert fm["messages"] < naive["messages"]


def test_naive_rule_misses_the_blackout():
    night = scenario_night("blackout")
    assert night.missed
    assert not score(night, run_naive(night))["warned"]
    assert score(night, run_fogmode(night))["warned"]


def test_random_nights_are_reproducible():
    a = random_night(random.Random(3), 0)
    b = random_night(random.Random(3), 0)
    assert [(o.reported_at, o.delay_min) for o in a.reports] == [(o.reported_at, o.delay_min) for o in b.reports]


def test_fog_mode_beats_naive_on_random_nights_and_is_calibrated():
    rng = random.Random(11)
    nights = [random_night(rng, i) for i in range(150)]
    fm_runs = [(n, run_fogmode(n)) for n in nights]
    fm = aggregate([score(n, r) for n, r in fm_runs])
    nv = aggregate([score(n, run_naive(n)) for n in nights])
    assert fm["flip_flops_per_trip"] < nv["flip_flops_per_trip"] / 2
    assert fm["messages_per_trip"] < nv["messages_per_trip"]
    assert fm["warned_in_time_pct"] >= nv["warned_in_time_pct"]
    cal = calibration(fm_runs)
    assert cal["mean_abs_gap_pct"] < 6  # when it says 70%, it's missed about 70% of the time
    assert cal["skill_pct"] > 40


def test_scoreboard_shape():
    sb = scoreboard(nights=30)
    assert len(sb["scenarios"]) == len(SCENARIOS)
    assert {"fogmode", "naive"} <= set(sb["random"])
    assert len(sb["calibration"]["bins"]) == 10
