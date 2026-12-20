"""All-India station directory: names (English and Hindi), state, zone, location and, where a public
source has one, the number of platforms with that source. Built by scripts/make_station_directory.py
from datameet/railways (CC0), Wikidata (CC0) and Wikipedia (CC BY-SA). It holds no train data."""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources
from typing import Any

from .models import Station

SOURCES = ("Station list: datameet/railways (CC0) and Wikidata (CC0). Platform counts: Wikidata (CC0) "
           "or Wikipedia (CC BY-SA), where they have one.")


@lru_cache(maxsize=1)
def _load() -> tuple[list[str], dict[str, list[Any]]]:
    doc = json.loads(resources.files("fogmode").joinpath("data/stations.json").read_text(encoding="utf-8"))
    return doc["fields"], doc["stations"]


def lookup(code: str) -> dict[str, Any] | None:
    fields, stations = _load()
    row = stations.get((code or "").strip().upper())
    return {"code": code.strip().upper(), **dict(zip(fields, row, strict=True))} if row else None


def search(query: str, limit: int = 12) -> list[dict[str, Any]]:
    """Code matches first, then names that start with the query, then names with a word that does."""
    q = (query or "").strip()
    if not q:
        return []
    fields, stations = _load()
    qu, ql = q.upper(), q.lower()
    ranked: list[tuple[int, int, str]] = []
    for code, row in stations.items():
        name, hi = (row[0] or "").lower(), row[1] or ""
        if code == qu:
            rank = 0
        elif code.startswith(qu):
            rank = 1
        elif name.startswith(ql) or hi.startswith(q):
            rank = 2
        elif any(w.startswith(ql) for w in name.split()) or any(w.startswith(q) for w in hi.split()):
            rank = 3
        else:
            continue
        ranked.append((rank, -(row[6] or 0), code))
    ranked.sort()
    return [lookup(code) for _, _, code in ranked[:limit]]  # type: ignore[misc]


def platforms(code: str) -> tuple[int, str] | tuple[None, None]:
    d = lookup(code)
    return (d["platforms"], d["platforms_source"]) if d and d["platforms"] else (None, None)


def station(code: str, transfer: tuple[float, float, float], name: str | None = None,
            lat: float | None = None, lng: float | None = None) -> Station:
    """A Station for any real code: directory names, location and platform count, with the given
    change-time estimate (no public source has those) and the provider's values as a fallback."""
    d = lookup(code) or {}
    return Station(
        code.upper(), d.get("name") or name or code.upper(), *transfer,
        platforms=d.get("platforms") or 0, platforms_source=d.get("platforms_source"),
        lat=d.get("lat") if d.get("lat") is not None else lat,
        lng=d.get("lng") if d.get("lng") is not None else lng,
        name_hi=d.get("name_hi"),
    )
