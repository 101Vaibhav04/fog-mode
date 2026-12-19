import pytest

from fogmode.timetable import Timetable, TimetableError


@pytest.fixture(scope="module")
def tt():
    return Timetable.load()


def test_sample_data_loads_and_is_labelled(tt):
    assert "SAMPLE" in tt.note
    assert {s.code for s in tt.stations()} >= {"NDLS", "LKO", "GKP", "CNB", "PRYJ"}


def test_corridors(tt):
    routes = {(c["from"], c["via"], c["to"]) for c in tt.corridors()}
    assert routes == {("NDLS", "LKO", "GKP"), ("NDLS", "CNB", "PRYJ")}


def test_overnight_leg_rolls_date(tt):
    leg = tt.make_leg(tt.entry("92411", "NDLS", "LKO"), "2026-12-20", 1)
    assert leg.sched_dep.isoformat() == "2026-12-20T22:15:00+05:30"
    assert leg.sched_arr.isoformat() == "2026-12-21T06:20:00+05:30"
    assert leg.feed_key == "92411#2026-12-20"


def test_connection_options_respect_min_transfer_and_next_day(tt):
    leg1 = tt.make_leg(tt.entry("92411", "NDLS", "LKO"), "2026-12-20", 1)
    opts = tt.connection_options(leg1, "GKP")
    first = opts[0]
    # 06:45 is 25 min after 06:20 (>= 8 min minimum change) so it is offered, on the NEXT day.
    assert first["leg"].train_no == "93503"
    assert first["leg"].date == "2026-12-21"
    assert first["gap_min"] == 25
    assert all(o["gap_min"] >= 8 for o in opts)
    assert "93505" in [o["leg"].train_no for o in opts]


def test_unknown_train(tt):
    with pytest.raises(TimetableError):
        tt.entry("00000", "NDLS", "LKO")
