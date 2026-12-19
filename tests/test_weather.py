"""Fog forecast: visibility -> severity, Open-Meteo parsing and fallback, and its effect on the engine."""

import io
import json

from conftest import obs_at
from fogmode import engine
from fogmode.models import FogForecast, Station
from fogmode.timeutil import add_minutes, combine
from fogmode.weather import OpenMeteo, pick, severity_from_visibility, simulated_forecast

LKO = Station("LKO", "Lucknow Charbagh", 8, 15, 25, 9, 26.832, 80.92)


def test_severity_bands():
    assert severity_from_visibility(100) == 1.0
    assert severity_from_visibility(350) == 0.6
    assert severity_from_visibility(800) == 0.3
    assert severity_from_visibility(5000) == 0.0
    assert severity_from_visibility(None) == 0.0


def test_pick_takes_the_worst_hour_on_the_approach():
    table = {"2026-12-21T04:00": 900.0, "2026-12-21T05:00": 150.0, "2026-12-21T06:00": 600.0}
    fc = pick(table, combine("2026-12-21", "06:20"), 2, "test")
    assert fc.visibility_m == 150 and fc.label == "dense fog" and fc.for_time == "2026-12-21T05:00"
    assert pick(table, combine("2026-12-25", "06:20"), 2, "test") is None


def test_open_meteo_parses_and_caches(monkeypatch):
    calls = []
    body = {"hourly": {"time": ["2026-12-21T05:00", "2026-12-21T06:00"], "visibility": [180.0, 240.0]}}

    def fake_urlopen(url, timeout):
        calls.append(url)
        return io.BytesIO(json.dumps(body).encode())

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    om = OpenMeteo()
    fc = om.forecast(LKO, combine("2026-12-21", "06:20"))
    assert fc.severity == 1.0 and fc.source == "Open-Meteo forecast"
    om.forecast(LKO, combine("2026-12-21", "06:20"))
    assert len(calls) == 1 and "latitude=26.832" in calls[0]


def test_open_meteo_failure_falls_back_to_no_forecast(monkeypatch):
    def boom(url, timeout):
        raise OSError("network down")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    assert OpenMeteo().forecast(LKO, combine("2026-12-21", "06:20")) is None
    assert OpenMeteo().forecast(Station("X", "No coords", 5, 10, 15), combine("2026-12-21", "06:20")) is None


def test_dense_fog_expects_more_delay_than_clear_air(legs):
    leg1, _ = legs
    obs = [obs_at(leg1, -200, 20)]
    now = add_minutes(leg1.sched_arr, -190)
    est = {
        label: engine.estimate_arrival(leg1.sched_dep, leg1.sched_arr, obs, now, fog=fc)
        for label, fc in (("clear", 0.0), ("unknown", None), ("dense", 1.0))
    }
    assert est["clear"].delay_min < est["unknown"].delay_min < est["dense"].delay_min


def test_forecast_is_explained(legs, lko):
    leg1, leg2 = legs
    fc = simulated_forecast(150, "2026-12-21T05:00")
    ev = engine.evaluate(
        leg1=leg1, leg2=leg2, obs1=[obs_at(leg1, -120, 30)], obs2=[], station=lko, mobility="normal",
        prev_state="ON_TRACK", last_alerts={}, risk_alert_active=False, candidates=[],
        now=add_minutes(leg1.sched_arr, -115), fog=fc,
    )
    assert any("Fog forecast" in line and "dense fog" in line for line in ev.explanation)
    assert ev.snapshot()["fog"]["label"] == "dense fog"
    assert isinstance(ev.fog, FogForecast)
