"""Before you travel: connection check, fog tonight and the station guide."""

import json
from datetime import datetime, timedelta

from fogmode import planner
from fogmode.handlers import api
from fogmode.timeutil import IST

CHECK = {"from": "NDLS", "via": "LKO", "to": "GKP", "date": "2026-12-20", "leg1_train": "92411"}


def call(path, qs=None):
    res = api.handler({"httpMethod": "GET", "path": path, "queryStringParameters": qs})
    return res["statusCode"], json.loads(res["body"])


def test_fog_nights_are_later_than_clear_nights():
    fog, clear = planner.arrival_delays(True), planner.arrival_delays(False)
    assert len(fog) == planner.SAMPLES
    assert sum(fog) / len(fog) > 2 * sum(clear) / len(clear)


def test_check_connection_ranks_gaps(svc):
    status, r = call("/api/check", CHECK)
    assert status == 200
    p = {o["train_no"]: o["p_fog"] for o in r["options"]}
    # A longer gap never fails more often, and fog is always worse than a clear night.
    gaps = sorted(r["options"], key=lambda o: o["gap_min"])
    assert all(a["p_fog"] >= b["p_fog"] for a, b in zip(gaps, gaps[1:], strict=False))
    assert all(o["p_fog"] >= o["p_clear"] for o in r["options"])
    assert p["93503"] > 0.5 and p["93507"] < planner.SAFE_P
    assert r["recommended"] == "93507"
    assert 60 <= r["safe_gap_min"] <= 150
    assert "simulated" in r["note"]


def test_assistance_needs_a_bigger_gap(svc):
    _, normal = call("/api/check", CHECK)
    _, assisted = call("/api/check", {**CHECK, "mobility": "assisted"})
    assert assisted["safe_gap_min"] > normal["safe_gap_min"]
    assert assisted["options"][1]["p_fog"] > normal["options"][1]["p_fog"]


def test_check_validation(svc):
    assert call("/api/check", {**CHECK, "mobility": "flying"})[0] == 400
    assert call("/api/check", {**CHECK, "leg1_train": "00000"})[0] == 400
    assert call("/api/check", {"from": "NDLS"})[0] == 400


class FakeWeather:
    source_name = "test forecast"

    def __init__(self, vis):
        self.vis = vis

    def hourly(self, station, start, end):
        if station.code == "PRYJ":
            return None  # one station's forecast fails
        hours = []
        t = start
        while t <= end:
            hours.append((t.strftime("%Y-%m-%dT%H:%M"), self.vis.get((station.code, t.hour), 3000.0)))
            t += timedelta(hours=1)
        return hours


def test_night_window():
    start, end = planner.night_window(datetime(2026, 12, 19, 15, 0, tzinfo=IST))
    assert (start.day, start.hour, end.day, end.hour) == (19, 18, 20, 10)
    start, _ = planner.night_window(datetime(2026, 12, 20, 4, 0, tzinfo=IST))  # still the night of the 19th
    assert (start.day, start.hour) == (19, 18)


def test_fog_tonight_sorts_thickest_first(svc):
    weather = FakeWeather({("LKO", 2): 150.0, ("LKO", 3): 180.0, ("LKO", 4): 600.0, ("GKP", 5): 450.0})
    out = planner.fog_tonight(svc.timetable.stations(), weather, datetime(2026, 12, 19, 20, 0, tzinfo=IST))
    rows = out["stations"]
    assert out["available"] and out["source"] == "test forecast"
    assert [r["code"] for r in rows[:2]] == ["LKO", "GKP"]
    lko = rows[0]
    assert lko["worst"] == {"time": "2026-12-20T02:00", "visibility_m": 150, "label": "dense fog"}
    assert (lko["fog_from"], lko["fog_until"]) == ("2026-12-20T02:00", "2026-12-20T04:00")
    assert len(lko["hours"]) == 17
    assert rows[-1]["code"] == "PRYJ" and rows[-1]["available"] is False


def test_fog_endpoint_without_a_forecast(svc):
    status, out = call("/api/fog")  # tests run with FOGMODE_WEATHER=off
    assert status == 200 and out["available"] is False and len(out["stations"]) == 5


def test_station_guide(svc):
    status, v = call("/api/stations/lko")
    assert status == 200 and v["station"]["code"] == "LKO"
    assert {d["train_no"] for d in v["departures"]} >= {"93505", "93507"}
    assert {a["train_no"] for a in v["arrivals"]} >= {"92411"}
    assert v["station"]["facilities"]["en"] and v["station"]["facilities"]["hi"]
    assert "SAMPLE" in v["data_note"]
    assert call("/api/stations/XYZ")[0] == 404
