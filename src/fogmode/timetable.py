"""Timetable lookups over the (sample) static reference data."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from importlib import resources
from pathlib import Path
from typing import Any

from .models import Leg, Station, TimetableEntry
from .timeutil import combine, minutes_between, parse_day


class TimetableError(ValueError):
    pass


class Timetable:
    def __init__(self, stations: dict[str, Station], entries: list[TimetableEntry], note: str = ""):
        self._stations = stations
        self._entries = entries
        self.note = note

    @classmethod
    def load(cls, path: str | Path | None = None) -> Timetable:
        if path:
            raw = Path(path).read_text(encoding="utf-8")
        else:
            raw = resources.files("fogmode").joinpath("data/timetable.json").read_text(encoding="utf-8")
        data = json.loads(raw)
        stations = {s["code"]: Station(**s) for s in data["stations"]}
        entries = [TimetableEntry(**e) for e in data["trains"]]
        return cls(stations, entries, data.get("_note", ""))

    # ---- stations and corridors -------------------------------------------------------

    def station(self, code: str) -> Station:
        try:
            return self._stations[code]
        except KeyError:
            raise TimetableError(f"Unknown station '{code}'") from None

    def stations(self) -> list[Station]:
        return list(self._stations.values())

    def corridors(self) -> list[dict[str, str]]:
        """Every from -> via -> to combination the timetable can serve with one change."""
        pairs = sorted({(e.from_code, e.to_code) for e in self._entries})
        out = []
        for a, b in pairs:
            for c, d in pairs:
                if b == c and a != d:
                    out.append(
                        {
                            "from": a,
                            "via": b,
                            "to": d,
                            "label": f"{self.station(a).name} → {self.station(b).name} → {self.station(d).name}",
                        }
                    )
        return out

    # ---- trains -------------------------------------------------------------------------

    def entries(self) -> list[TimetableEntry]:
        return list(self._entries)

    def trains(self, from_code: str, to_code: str) -> list[TimetableEntry]:
        return sorted(
            (e for e in self._entries if e.from_code == from_code and e.to_code == to_code),
            key=lambda e: e.dep,
        )

    def entry(self, train_no: str, from_code: str, to_code: str) -> TimetableEntry:
        for e in self._entries:
            if e.train_no == train_no and e.from_code == from_code and e.to_code == to_code:
                return e
        raise TimetableError(f"Train {train_no} does not run {from_code} → {to_code} in the timetable")

    def make_leg(self, entry: TimetableEntry, day: str, index: int) -> Leg:
        d = parse_day(day).isoformat()
        return Leg(
            index=index,
            train_no=entry.train_no,
            train_name=entry.name,
            from_code=entry.from_code,
            to_code=entry.to_code,
            date=d,
            sched_dep=combine(d, entry.dep),
            sched_arr=combine(d, entry.arr, entry.arr_day_offset),
            dep_platform=entry.dep_platform,
            arr_platform=entry.arr_platform,
            feed_key=f"{entry.train_no}#{d}",
        )

    def departures(self, from_code: str, to_code: str, after: datetime, hours: float) -> list[Leg]:
        """Concrete departures (any day) leaving from_code between `after` and `after + hours`."""
        until = after + timedelta(hours=hours)
        legs = []
        start = after.date() - timedelta(days=1)
        for n in range(int(hours // 24) + 3):
            day = (start + timedelta(days=n)).isoformat()
            for e in self.trains(from_code, to_code):
                leg = self.make_leg(e, day, 2)
                if after <= leg.sched_dep <= until:
                    legs.append(leg)
        return sorted(legs, key=lambda leg: leg.sched_dep)

    def connection_options(self, leg1: Leg, to_code: str, hours: float = 12) -> list[dict[str, Any]]:
        """Second-leg trains a traveller could plan to connect into after leg1."""
        st = self.station(leg1.to_code)
        earliest = leg1.sched_arr + timedelta(minutes=st.transfer_min)
        out = []
        for leg in self.departures(leg1.to_code, to_code, earliest, hours):
            gap = minutes_between(leg1.sched_arr, leg.sched_dep)
            out.append({"leg": leg, "gap_min": round(gap), "buffer_min": round(gap - st.transfer_typical)})
        return out
