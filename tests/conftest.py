from __future__ import annotations

import os

import pytest

os.environ["FOGMODE_WEATHER"] = "off"  # never call the real weather API from tests
os.environ["FOGMODE_RAILRADAR"] = "off"  # ... or RailRadar (tests that need it build their own fake client)
os.environ.setdefault("FOGMODE_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")  # TestClient's host name

from fogmode.models import Leg, Observation, Station
from fogmode.timeutil import IST, add_minutes, combine


@pytest.fixture
def svc():
    from fogmode.config import build_local, set_services

    s = build_local(raise_errors=True)
    set_services(s)
    yield s
    set_services(None)


@pytest.fixture
def lko() -> Station:
    return Station("LKO", "Lucknow Charbagh", 8, 15, 25, 9)


@pytest.fixture
def legs():
    leg1 = Leg(1, "92411", "Fogline Express", "NDLS", "LKO", "2026-12-20",
               combine("2026-12-20", "22:15"), combine("2026-12-21", "06:20"),
               arr_platform="1", feed_key="92411#2026-12-20")
    leg2 = Leg(2, "93505", "Purvanchal Intercity", "LKO", "GKP", "2026-12-21",
               combine("2026-12-21", "07:15"), combine("2026-12-21", "12:25"),
               dep_platform="6", feed_key="93505#2026-12-21")
    return leg1, leg2


def obs_at(leg: Leg, t_rel_arr: float, delay: float, **kw) -> Observation:
    """Observation reported t_rel_arr minutes relative to leg's scheduled arrival."""
    return Observation(leg.feed_key, add_minutes(leg.sched_arr, t_rel_arr), delay, **kw)


__all__ = ["IST", "Observation", "obs_at"]
