"""Real Indian Railways trains via RailRadar (https://railradar.in): OFF until RAILRADAR_API_KEY is set.

RailRadar's free plan allows 500 requests a month (30 a minute) for non-commercial use. Its live
positions are crowdsourced GPS, so everything from here is labelled "unofficial". To stay inside the
free plan:
  * a counter stops at 450 requests per calendar month (QUOTA_LIMIT), and the UI shows what is left;
  * every response is cached in the local, git-ignored database (schedules 7 days, connections 1 day,
    live status 10 minutes), so the risk evaluator never calls the API itself;
  * live status is polled every 15 minutes, and only while a trip is in progress (feed_poller).

The key lives in the environment or in a git-ignored `.env` file; it is never logged or returned by the API.

Endpoints used (base https://api.railradar.in/v1, header X-Api-Key):
  GET /trains/{number}                      schedule: route with station codes, times, day, platform
  GET /trains/between/{from}/{to}?date=     trains between two stations on a date
  GET /trains/{number}/live?date=           running status, delay at each stop
The parser below accepts a few spellings of each field (and an optional {"data": ...} wrapper),
so a small change in the response shape degrades gracefully instead of breaking a live trip.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from . import directory
from .models import Leg, Observation, Station, TimetableEntry
from .ports import Table
from .timetable import Timetable, TimetableError
from .timeutil import IST, combine, now_ist, parse_day

log = logging.getLogger(__name__)

BASE_URL = "https://api.railradar.in/v1"
QUOTA_LIMIT = 450  # of the free plan's 500 a month: leave a margin
PER_MINUTE_LIMIT = 25  # of 30
SOURCE = "RailRadar (unofficial)"
DATA_NOTE = "Real trains: schedules and running status from RailRadar (crowdsourced, unofficial)."
TTL = {"schedule": 7 * 86400, "between": 86400, "live": 600}
DEFAULT_TRANSFER = (8.0, 15.0, 30.0)  # no source publishes platform-change times: a labelled estimate
ROOT = Path(__file__).resolve().parents[2]


class RailRadarError(Exception):
    pass


class QuotaExceeded(RailRadarError):
    pass


def load_key(env_file: Path | None = None) -> str | None:
    """RAILRADAR_API_KEY from the environment, else from a local .env file (KEY=value lines)."""
    key = os.environ.get("RAILRADAR_API_KEY", "").strip()
    if key:
        return key
    path = env_file or ROOT / ".env"
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.strip().partition("=")
            if sep and name.strip() == "RAILRADAR_API_KEY":
                return value.strip().strip("\"'") or None
    except OSError:
        pass
    return None


# ---- the HTTP client, with a monthly quota and a cache in the local table ------------------------


class RailRadar:
    def __init__(self, key: str, table: Table, base_url: str = BASE_URL, timeout_s: float = 8.0):
        self._key = key
        self.table = table
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self._lock = threading.Lock()
        self._recent: list[float] = []
        self.timetable = RailRadarTimetable(self)

    def __repr__(self) -> str:  # never show the key
        return "RailRadar(key=***)"

    # quota ---------------------------------------------------------------------------------

    @staticmethod
    def _month(now: datetime | None = None) -> str:
        return (now or now_ist()).strftime("%Y-%m")

    def used(self) -> int:
        item = self.table.get("RAILRADAR#QUOTA", self._month())
        return int(item["count"]) if item else 0

    def status(self) -> dict[str, Any]:
        used = self.used()
        return {"enabled": True, "month": self._month(), "used": used, "limit": QUOTA_LIMIT,
                "remaining": max(0, QUOTA_LIMIT - used), "note": DATA_NOTE}

    def _take_quota(self) -> None:
        with self._lock:
            used = self.used()
            if used >= QUOTA_LIMIT:
                raise QuotaExceeded(f"RailRadar monthly budget used up ({used}/{QUOTA_LIMIT}); cached data only")
            now = time.monotonic()
            self._recent = [t for t in self._recent if now - t < 60]
            if len(self._recent) >= PER_MINUTE_LIMIT:
                raise QuotaExceeded("RailRadar per-minute limit reached; try again shortly")
            self._recent.append(now)
            self.table.put({"pk": "RAILRADAR#QUOTA", "sk": self._month(), "type": "quota", "count": used + 1})

    # requests ------------------------------------------------------------------------------

    def get(self, kind: str, path: str, params: dict[str, str] | None = None) -> Any:
        """Cached GET. `kind` picks the cache lifetime (schedule / between / live)."""
        query = f"?{urllib.parse.urlencode(params)}" if params else ""
        cache_key = f"{path}{query}"
        hit = self.table.get("RAILRADAR#CACHE", cache_key)
        if hit and time.time() - float(hit["fetched_at"]) < TTL[kind]:
            return json.loads(hit["body"])
        self._take_quota()
        req = urllib.request.Request(
            f"{self.base_url}{path}{query}",
            headers={"X-Api-Key": self._key, "Accept": "application/json", "User-Agent": "fog-mode/0.1"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as r:  # noqa: S310
                body = r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if hit:  # serve stale data rather than nothing
                log.warning("RailRadar %s failed (%s); using cached copy", path, e.code)
                return json.loads(hit["body"])
            raise RailRadarError(f"RailRadar returned HTTP {e.code} for {path}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if hit:
                return json.loads(hit["body"])
            raise RailRadarError(f"RailRadar unreachable: {e}") from None
        data = json.loads(body)
        self.table.put({"pk": "RAILRADAR#CACHE", "sk": cache_key, "type": "cache", "fetched_at": time.time(),
                        "body": body})
        return data

    def schedule(self, train_no: str) -> dict[str, Any]:
        return _unwrap(self.get("schedule", f"/trains/{urllib.parse.quote(train_no, safe='')}"))

    def between(self, from_code: str, to_code: str, day: str) -> list[dict[str, Any]]:
        q = lambda v: urllib.parse.quote(str(v), safe="")  # noqa: E731  # never let input reshape the URL
        data = _unwrap(self.get("between", f"/trains/between/{q(from_code)}/{q(to_code)}", {"date": day}))
        trains = data.get("trains") if isinstance(data, dict) else data
        return list(trains or [])

    def live(self, train_no: str, day: str) -> dict[str, Any]:
        return _unwrap(self.get("live", f"/trains/{urllib.parse.quote(train_no, safe='')}/live", {"date": day}))

    # running status -> Observation ---------------------------------------------------------

    def observation(self, leg: Leg, station_code: str, now: datetime | None = None) -> Observation | None:
        """The latest delay of `leg`'s train at `station_code` (its arrival there, if it has arrived)."""
        origin_day = leg.origin_date or leg.date
        return parse_live(self.live(leg.train_no, origin_day), leg.feed_key, station_code, now or now_ist())


# ---- timetable over RailRadar ----------------------------------------------------------------------


class RailRadarTimetable(Timetable):
    """Same interface as the sample Timetable, for any real station pair. Stations are learned from the
    schedules and connection lists RailRadar returns, and remembered in the local table."""

    def __init__(self, client: RailRadar):
        super().__init__({}, [], DATA_NOTE)
        self.client = client

    def _remember(self, st: Station) -> None:
        if st.code not in self._stations:
            self._stations[st.code] = st
            self.client.table.put({"pk": "RAILRADAR#STATION", "sk": st.code, "type": "station", **st.to_dict()})

    def station(self, code: str) -> Station:
        code = code.upper()
        if code in self._stations:
            return self._stations[code]
        item = self.client.table.get("RAILRADAR#STATION", code)
        if item and not directory.lookup(code):
            st = Station(**{k: item[k] for k in Station.__dataclass_fields__ if k in item})
        else:  # the directory has better names than the provider, and Hindi names too
            item = item or {}
            st = directory.station(code, DEFAULT_TRANSFER, item.get("name"), item.get("lat"), item.get("lng"))
        self._stations[code] = st
        return st

    def entry(self, train_no: str, from_code: str, to_code: str) -> TimetableEntry:
        try:
            sched = self.client.schedule(train_no)
        except RailRadarError as e:
            raise TimetableError(str(e)) from None
        stops = [_stop(s) for s in sched.get("route") or sched.get("stops") or []]
        for s in stops:
            if s["code"]:
                self._remember(directory.station(s["code"], DEFAULT_TRANSFER, s["name"], s["lat"], s["lng"]))
        a = next((s for s in stops if s["code"] == from_code.upper() and s["halt"]), None)
        b = next((s for s in stops if s["code"] == to_code.upper() and s["halt"]), None)
        if not a or not b or stops.index(a) >= stops.index(b) or not a["dep"] or not b["arr"]:
            raise TimetableError(f"Train {train_no} does not stop at {from_code} and then {to_code}")
        train = sched.get("train") if isinstance(sched.get("train"), dict) else sched
        number = _first(train, "number", "trainNumber") or train_no
        return TimetableEntry(
            train_no=str(number),
            name=str(_first(train, "name", "trainName") or f"Train {number}"),
            from_code=a["code"], to_code=b["code"], dep=a["dep"], arr=b["arr"],
            arr_day_offset=b["arr_day"] - a["dep_day"], dep_platform=a["platform"], arr_platform=b["platform"],
            origin_day_offset=a["dep_day"] - 1,
        )

    def make_leg(self, entry: TimetableEntry, day: str, index: int) -> Leg:
        leg = super().make_leg(entry, day, index)
        leg.origin_date = (parse_day(day) - timedelta(days=entry.origin_day_offset)).isoformat()
        return leg

    def trains(self, from_code: str, to_code: str) -> list[TimetableEntry]:
        raise TimetableError("Use departures() for real trains")

    def departures(self, from_code: str, to_code: str, after: datetime, hours: float) -> list[Leg]:
        until = after + timedelta(hours=hours)
        legs: list[Leg] = []
        day = after.astimezone(IST).date()
        while combine(day.isoformat(), "00:00") <= until:
            try:
                rows = self.client.between(from_code.upper(), to_code.upper(), day.isoformat())
            except RailRadarError as e:
                log.warning("RailRadar connections %s→%s unavailable: %s", from_code, to_code, e)
                rows = []
            for row in rows:
                leg = _between_leg(row, from_code.upper(), to_code.upper(), day)
                if leg and after <= leg.sched_dep <= until:
                    legs.append(leg)
            day += timedelta(days=1)
        return sorted(legs, key=lambda leg: leg.sched_dep)


# ---- parsing (tolerant of small differences in field names) -----------------------------------------


def _unwrap(data: Any) -> Any:
    return data.get("data", data) if isinstance(data, dict) else data


def _first(d: dict[str, Any], *keys: str) -> Any:
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def _hhmm(value: Any) -> str | None:
    if not value:
        return None
    s = str(value)
    if "T" in s:  # an ISO timestamp
        return s.split("T", 1)[1][:5]
    return s[:5] if len(s) >= 5 and s[2] == ":" else None


def _stop(s: dict[str, Any]) -> dict[str, Any]:
    st = s.get("station") if isinstance(s.get("station"), dict) else {}
    return {
        "code": str(_first(st, "code", "stationCode") or _first(s, "stationCode", "code") or "").upper(),
        "name": _first(st, "name", "stationName") or _first(s, "stationName", "name"),
        "lat": _first(st, "lat", "latitude") or _first(s, "lat", "latitude"),
        "lng": _first(st, "lng", "lon", "longitude") or _first(s, "lng", "lon", "longitude"),
        "arr": _hhmm(_first(s, "arrival", "scheduledArrival", "arrivalTime")),
        "dep": _hhmm(_first(s, "departure", "scheduledDeparture", "departureTime")),
        "day": int(_first(s, "day", "arrivalDay", "departureDay", "dayCount") or 1),
        "arr_day": int(_first(s, "arrivalDay", "day", "departureDay", "dayCount") or 1),
        "dep_day": int(_first(s, "departureDay", "day", "arrivalDay", "dayCount") or 1),
        "halt": s.get("isHalt") is not False,  # trains pass some stations without stopping
        "platform": (str(_first(s, "platform", "platformNumber")) if _first(s, "platform", "platformNumber")
                     else None),
    }


def _between_leg(row: dict[str, Any], from_code: str, to_code: str, day: date) -> Leg | None:
    frm = row.get("fromStation") if isinstance(row.get("fromStation"), dict) else row.get("from") or {}
    to = row.get("toStation") if isinstance(row.get("toStation"), dict) else row.get("to") or {}
    frm = frm if isinstance(frm, dict) else {}
    to = to if isinstance(to, dict) else {}
    dep = _hhmm(_first(frm, "departure", "departureTime") or _first(row, "departureTime", "departure"))
    arr = _hhmm(_first(to, "arrival", "arrivalTime") or _first(row, "arrivalTime", "arrival"))
    train = row.get("train") if isinstance(row.get("train"), dict) else {}
    number = _first(train, "number", "trainNumber") or _first(row, "trainNumber", "number")
    if not (dep and arr and number):
        return None
    run_days = train.get("runDays")
    from_day = int(_first(frm, "day", "departureDay") or 1)
    if run_days:  # run days count from the train's origin, which may be a day or two before this station
        origin = day - timedelta(days=from_day - 1)
        if origin.strftime("%a").lower() not in [str(x).lower()[:3] for x in run_days]:
            return None
    offset = _first(row, "arrivalDayOffset", "daysToArrive")
    if offset is None and _first(to, "day", "arrivalDay") is not None:
        offset = int(_first(to, "day", "arrivalDay")) - from_day
    offset = int(offset) if offset is not None else (1 if arr < dep else 0)
    d = day.isoformat()
    name = _first(train, "name", "trainName") or _first(row, "trainName", "name")
    return Leg(
        index=2, train_no=str(number), train_name=str(name or f"Train {number}"),
        from_code=from_code, to_code=to_code, date=d, sched_dep=combine(d, dep), sched_arr=combine(d, arr, offset),
        dep_platform=_first(frm, "platform"), arr_platform=_first(to, "platform"), feed_key=f"{number}#{d}",
    )


def _when(value: Any, fallback: datetime) -> datetime:
    if value in (None, ""):
        return fallback
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, IST)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return (dt if dt.tzinfo else dt.replace(tzinfo=IST)).astimezone(IST)
    except ValueError:
        return fallback


def parse_live(data: dict[str, Any], feed_key: str, station_code: str, now: datetime) -> Observation | None:
    if not isinstance(data, dict):
        return None
    reported = min(_when(_first(data, "lastUpdatedAt", "updatedAt", "lastUpdated"), now), now)
    stops = data.get("route") or data.get("stops") or []
    stop = next((s for s in stops if str(_first(s, "stationCode", "code") or
                                          _first(s.get("station") or {}, "code") or "").upper() == station_code), None)
    delay = None
    arrived = False
    if stop:
        delay = _first(stop, "delayArrival", "arrivalDelay", "delayInArrival", "delayMinutes")
        arrived = bool(_first(stop, "actualArrival", "hasArrived")) and stop.get("hasArrived", True) is not False
        if arrived and _first(stop, "actualArrival"):
            reported = min(_when(stop["actualArrival"], reported), now)
    if delay is None:
        delay = _first(data, "delayMinutes", "delay", "currentDelay")
    if delay is None:
        return None
    return Observation(feed_key, reported, float(delay), SOURCE, station_code if arrived else None, arrived)


def status(svc_railradar: RailRadar | None) -> dict[str, Any]:
    if svc_railradar is None:
        return {"enabled": False, "note": "Real train data is off. Add RAILRADAR_API_KEY to a local .env file "
                                          "(never commit it) and restart the server."}
    return svc_railradar.status()


