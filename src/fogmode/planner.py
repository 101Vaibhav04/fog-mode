"""Before you book: how often does a connection fail on a foggy night? And how foggy is it tonight?

check_connection runs the first train's arrival delay through the same drifting-delay model the
scoreboard's simulated fog nights use, adds the change time at the interchange (platforms, luggage,
assistance), and counts how often the second train would already have left. These are estimates from
simulated nights, not from real history, and the page says so.

fog_tonight asks the weather provider (Open-Meteo for real use, nothing in tests) for each station's
hourly visibility over tonight and reports the thickest fog expected.
"""

from __future__ import annotations

import random
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any

from . import engine
from .models import FogForecast, Station
from .timeutil import IST, now_ist
from .weather import severity_from_visibility

SAMPLES = 4000
SAFE_P = 0.10  # we call a connection "safe" when it fails on fewer than 1 in 10 foggy nights
NOTE = "Estimated from 4,000 simulated winter nights, not from real train history."


@lru_cache(maxsize=2)
def arrival_delays(foggy: bool, n: int = SAMPLES, seed: int = 11) -> tuple[float, ...]:
    """Minutes late the first train reaches the interchange, one per simulated night.

    The same drift model as evaluation.random_night: an initial delay, a steady gain (much faster in
    fog), sometimes a sudden stop, sometimes a recovery.
    """
    rng = random.Random(f"{seed}-{foggy}")
    out = []
    for _ in range(n):
        rate = rng.uniform(0.02, 0.18) if foggy else rng.uniform(-0.05, 0.05)
        delay = rng.uniform(0, 15)
        jump_t = rng.randint(-240, -20) if rng.random() < 0.15 else None
        jump = rng.uniform(20, 60)
        recover_t = rng.randint(-200, -40) if rng.random() < 0.15 else None
        t = -300
        while True:
            if jump_t is not None and t >= jump_t:
                delay += jump
                jump_t = None
            if recover_t is not None and t >= recover_t:
                rate = -abs(rate) * 0.6
                recover_t = None
            delay = max(0.0, delay + rate * 10 + rng.gauss(0, 1.5))
            if t >= delay:
                break
            t += 10
        out.append(delay)
    return tuple(sorted(out))


def _transfer_samples(station: Station, arr_pf: str | None, dep_pf: str | None, mobility: str,
                      learned: tuple[int, float, float] | None, n: int) -> list[float]:
    est = engine.estimate_transfer(station, arr_pf, dep_pf, mobility, learned=learned)
    rng = random.Random(f"transfer-{station.code}-{arr_pf}-{dep_pf}-{mobility}")
    return [max(est.min_min, rng.gauss(est.mean_min, est.sigma_min)) for _ in range(n)]


def miss_chance(gap_min: float, delays: tuple[float, ...], transfers: list[float]) -> float:
    missed = sum(1 for d, x in zip(delays, transfers, strict=False) if d + x > gap_min)
    return missed / len(delays)


def safe_gap(delays: tuple[float, ...], transfers: list[float], p: float = SAFE_P) -> int:
    """Smallest gap (min) that fails on fewer than p of the simulated nights."""
    need = sorted(d + x for d, x in zip(delays, transfers, strict=False))
    return int(round(need[min(len(need) - 1, int(len(need) * (1 - p)))]))


def verdict(p_fog: float) -> str:
    if p_fog < SAFE_P:
        return "safe"
    if p_fog < 0.3:
        return "tight"
    return "risky"


def check_connection(station: Station, leg1: dict[str, Any], options: list[dict[str, Any]], mobility: str = "normal",
                     learned: tuple[int, float, float] | None = None) -> dict[str, Any]:
    """leg1 and options are the dicts leg1_options / leg2_options return."""
    fog_d, clear_d = arrival_delays(True), arrival_delays(False)
    rows = []
    for o in options:
        xs = _transfer_samples(station, leg1.get("arr_platform"), o.get("dep_platform"), mobility, learned, len(fog_d))
        p_fog, p_clear = miss_chance(o["gap_min"], fog_d, xs), miss_chance(o["gap_min"], clear_d, xs)
        rows.append({**o, "p_fog": round(p_fog, 3), "p_clear": round(p_clear, 3), "verdict": verdict(p_fog)})
    unknown = _transfer_samples(station, leg1.get("arr_platform"), None, mobility, learned, len(fog_d))
    recommended = next((r for r in rows if r["verdict"] == "safe"), None)
    return {
        "leg1": leg1,
        "station": station.to_dict(),
        "mobility": mobility,
        "options": rows,
        "safe_gap_min": safe_gap(fog_d, unknown),
        "recommended": recommended["train_no"] if recommended else None,
        "note": NOTE,
    }


# ---- fog tonight ------------------------------------------------------------------------------------


def night_window(now: datetime | None = None) -> tuple[datetime, datetime]:
    """Tonight, 18:00 to 10:00 the next morning (IST). Before 10:00 it is the night still under way."""
    now = (now or now_ist()).astimezone(IST)
    start = now.replace(hour=18, minute=0, second=0, microsecond=0)
    if now.hour < 10:
        start -= timedelta(days=1)
    return start, start + timedelta(hours=16)


def _label(visibility_m: float) -> str:
    return FogForecast(severity_from_visibility(visibility_m), visibility_m, "").label


def fog_tonight(stations: list[Station], weather: Any, now: datetime | None = None) -> dict[str, Any]:
    start, end = night_window(now)
    hourly = getattr(weather, "hourly", None)
    if hourly:
        with ThreadPoolExecutor(max_workers=8) as pool:  # one forecast request per station, side by side
            tables = list(pool.map(lambda st: hourly(st, start, end), stations))
    else:
        tables = [None] * len(stations)
    rows = []
    for st, hours in zip(stations, tables, strict=True):
        row: dict[str, Any] = {"code": st.code, "name": st.name, "name_hi": st.name_hi, "available": bool(hours)}
        if hours:
            worst_t, worst_v = min(hours, key=lambda hv: hv[1])
            foggy = [t for t, v in hours if v < 1000]
            row.update({
                "worst": {"time": worst_t, "visibility_m": round(worst_v), "label": _label(worst_v)},
                "fog_from": foggy[0] if foggy else None,
                "fog_until": foggy[-1] if foggy else None,
                "hours": [{"time": t, "visibility_m": round(v), "label": _label(v)} for t, v in hours],
            })
        rows.append(row)
    rows.sort(key=lambda r: r["worst"]["visibility_m"] if r["available"] else 1e9)
    return {
        "from": start.isoformat(timespec="minutes"),
        "until": end.isoformat(timespec="minutes"),
        "stations": rows,
        "available": any(r["available"] for r in rows),
        "source": getattr(weather, "source_name", None),
    }
