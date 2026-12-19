"""Fog forecast near the interchange: how foggy will it be when the first train gets there?

Live trips ask Open-Meteo (free, no key, CC BY 4.0: https://open-meteo.com) for hourly visibility.
Demo trips and simulated nights use a simulated forecast so they work offline and stay repeatable.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from typing import Protocol

from .models import FogForecast, Station
from .timeutil import IST

log = logging.getLogger(__name__)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
ATTRIBUTION = "Weather data by Open-Meteo.com (CC BY 4.0)"

# Visibility (metres) for the demo scenarios: the story each one tells.
DEMO_VISIBILITY = {
    "on_time": 4000.0,
    "creeping_delay": 150.0,
    "blackout": 120.0,
    "sudden_jump": 800.0,
    "conflicting": 400.0,
    "recovery": 700.0,
}


def severity_from_visibility(visibility_m: float | None) -> float:
    """0 = clear, 1 = dense fog (the IMD calls visibility under 200 m 'dense fog')."""
    if visibility_m is None:
        return 0.0
    if visibility_m < 200:
        return 1.0
    if visibility_m < 500:
        return 0.6
    if visibility_m < 1000:
        return 0.3
    return 0.0


def simulated_forecast(visibility_m: float, for_time: str = "") -> FogForecast:
    return FogForecast(severity_from_visibility(visibility_m), visibility_m, "simulated (demo)", for_time)


class WeatherProvider(Protocol):
    def forecast(self, station: Station, at: datetime) -> FogForecast | None: ...


class NoWeather:
    """Used in tests and when FOGMODE_WEATHER=off: no forecast, the engine uses its average prior."""

    def forecast(self, station: Station, at: datetime) -> FogForecast | None:
        return None


class OpenMeteo:
    """Hourly visibility from Open-Meteo, cached per station for an hour. Any failure returns None."""

    def __init__(self, ttl_s: float = 3600, timeout_s: float = 4.0, window_h: int = 2):
        self.ttl_s = ttl_s
        self.timeout_s = timeout_s
        self.window_h = window_h
        self._cache: dict[str, tuple[float, dict[str, float]]] = {}
        self._lock = threading.Lock()

    def _hourly(self, station: Station) -> dict[str, float] | None:
        with self._lock:
            hit = self._cache.get(station.code)
            if hit and time.monotonic() - hit[0] < self.ttl_s:
                return hit[1]
        q = urllib.parse.urlencode(
            {
                "latitude": station.lat,
                "longitude": station.lng,
                "hourly": "visibility",
                "timezone": "Asia/Kolkata",
                "forecast_days": 3,
                "past_days": 1,
            }
        )
        try:
            with urllib.request.urlopen(f"{OPEN_METEO_URL}?{q}", timeout=self.timeout_s) as r:  # noqa: S310
                data = json.load(r)
            hourly = data["hourly"]
            table = {t: float(v) for t, v in zip(hourly["time"], hourly["visibility"], strict=False) if v is not None}
        except Exception as e:  # network down, rate limited, odd response: fall back to the prior
            log.warning("Open-Meteo forecast failed for %s: %s", station.code, e)
            return None
        with self._lock:
            self._cache[station.code] = (time.monotonic(), table)
        return table

    def forecast(self, station: Station, at: datetime) -> FogForecast | None:
        if station.lat is None or station.lng is None:
            return None
        table = self._hourly(station)
        if not table:
            return None
        return pick(table, at, self.window_h, "Open-Meteo forecast")

    source_name = "Open-Meteo forecast"

    def hourly(self, station: Station, start: datetime, end: datetime) -> list[tuple[str, float]] | None:
        """(hour, visibility in metres) for every forecast hour from start to end, or None."""
        if station.lat is None or station.lng is None:
            return None
        table = self._hourly(station)
        if not table:
            return None
        out, t = [], start.astimezone(IST).replace(minute=0, second=0, microsecond=0)
        while t <= end:
            key = t.strftime("%Y-%m-%dT%H:%M")
            if key in table:
                out.append((key, table[key]))
            t += timedelta(hours=1)
        return out or None


def pick(table: dict[str, float], at: datetime, window_h: int, source: str) -> FogForecast | None:
    """Worst (lowest) visibility over the hours the train approaches the station."""
    at = at.astimezone(IST).replace(minute=0, second=0, microsecond=0)
    hours = [(at - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(window_h, -1, -1)]
    seen = [(h, table[h]) for h in hours if h in table]
    if not seen:
        return None
    hour, vis = min(seen, key=lambda hv: hv[1])
    return FogForecast(severity_from_visibility(vis), round(vis), source, hour)
