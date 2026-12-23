"""Real trains via RailRadar, against a fake HTTP server. The JSON below is TEST DATA in the shape of
RailRadar's documented responses (invented train numbers 99xxx), not real schedules."""

import io
import json
import time
from datetime import timedelta

import pytest

from fogmode import engine, service
from fogmode.config import build_local, set_services
from fogmode.railradar import QUOTA_LIMIT, QuotaExceeded, RailRadar, load_key, parse_live, status
from fogmode.timeutil import IST, combine, now_ist

# A real trip is refused once its train has left, so the test trip always runs two days from today.
D0 = (now_ist().date() + timedelta(days=2)).isoformat()  # the night train leaves
D1 = (now_ist().date() + timedelta(days=3)).isoformat()  # it reaches Lucknow, the connection leaves

SCHEDULES = {
    "99001": {"data": {"trainNumber": "99001", "trainName": "Test Night Express", "route": [
        {"station": {"code": "NDLS", "name": "New Delhi", "lat": 28.64, "lng": 77.22},
         "arrival": None, "departure": "22:15", "day": 1, "platform": "8"},
        {"station": {"code": "LKO", "name": "Lucknow Charbagh", "lat": 26.83, "lng": 80.92},
         "arrival": "06:20", "departure": "06:30", "day": 2, "platform": "1"},
        {"station": {"code": "GKP", "name": "Gorakhpur", "lat": 26.76, "lng": 83.38},
         "arrival": "11:00", "departure": None, "day": 2}]}},
    "99003": {"data": {"trainNumber": "99003", "trainName": "Test Intercity", "route": [
        {"stationCode": "BSB", "stationName": "Varanasi", "departure": "01:00", "day": 1},
        {"stationCode": "LKO", "stationName": "Lucknow Charbagh", "arrival": "07:05", "departure": "07:15",
         "day": 1, "platform": "6"},
        {"stationCode": "GKP", "stationName": "Gorakhpur", "arrival": "12:25", "day": 1}]}},
}
BETWEEN = {"data": {"trains": [
    {"trainNumber": "99003", "trainName": "Test Intercity", "fromStation": {"code": "LKO", "departure": "07:15"},
     "toStation": {"code": "GKP", "arrival": "12:25"}},
    {"trainNumber": "99005", "trainName": "Test Mail", "departureTime": "09:15", "arrivalTime": "14:25"},
]}}


def live(delay, updated, arrived=False):
    stop = {"stationCode": "LKO", "scheduledArrival": "06:20", "delayArrival": delay}
    if arrived:
        stop["actualArrival"] = updated
    return {"data": {"trainNumber": "99001", "delayMinutes": delay, "lastUpdatedAt": updated,
                     "route": [{"stationCode": "NDLS", "delayDeparture": 0}, stop]}}


class FakeRailRadar:
    def __init__(self):
        self.calls = []
        self.live = live(10, f"{D1}T00:30:00+05:30")

    def __call__(self, req, timeout):
        url = req.full_url
        self.calls.append(url)
        assert req.headers.get("X-api-key") == "test-key"
        path = url.split("/v1", 1)[1]
        if path.startswith("/trains/between/LKO/GKP"):
            body = BETWEEN
        elif "/live" in path:
            body = self.live
        else:
            body = SCHEDULES[path.split("/")[2].split("?")[0]]
        return io.BytesIO(json.dumps(body).encode())


@pytest.fixture
def rr(monkeypatch):
    fake = FakeRailRadar()
    monkeypatch.setattr("urllib.request.urlopen", fake)
    svc = build_local(raise_errors=True)
    svc.railradar = RailRadar("test-key", svc.table)
    set_services(svc)
    yield svc, fake
    set_services(None)


REAL_TRIP = {"source": "railradar", "from": "ndls", "via": "lko", "to": "gkp", "date": D0,
             "leg1_train": "99001", "leg2_train": "99003"}


def test_key_comes_from_env_or_dotenv(tmp_path, monkeypatch):
    monkeypatch.delenv("RAILRADAR_API_KEY", raising=False)
    env = tmp_path / ".env"
    assert load_key(env) is None
    env.write_text("OTHER=1\nRAILRADAR_API_KEY='abc123'\n", encoding="utf-8")
    assert load_key(env) == "abc123"
    monkeypatch.setenv("RAILRADAR_API_KEY", "from-env")
    assert load_key(env) == "from-env"


def test_off_without_a_key(svc):
    assert svc.railradar is None
    assert status(None)["enabled"] is False
    with pytest.raises(service.ServiceError, match="RAILRADAR_API_KEY"):
        service.create_trip(svc, REAL_TRIP)


def test_real_trip_from_schedules(rr):
    svc, fake = rr
    trip = service.create_trip(svc, REAL_TRIP)
    l1, l2 = trip.legs
    assert trip.mode == "live" and trip.source == "railradar"
    assert (l1.train_no, l1.from_code, l1.to_code) == ("99001", "NDLS", "LKO")
    assert l1.sched_arr == combine(D1, "06:20") and l1.arr_platform == "1"
    assert l2.train_no == "99003" and l2.dep_platform == "6" and l2.origin_date == D1
    st = svc.railradar.timetable.station("LKO")
    assert st.name == "Lucknow Charbagh" and abs(st.lat - 26.83) < 0.01
    # names, Hindi names and platform counts come from the station directory, not the provider
    gkp = svc.railradar.timetable.station("GKP")
    assert gkp.name == "Gorakhpur Junction" and gkp.name_hi and gkp.platforms_source in ("Wikidata", "Wikipedia")
    # the change time uses this train pair's own platforms (1 -> 6), not a guess
    tr = engine.estimate_transfer(st, l1.arr_platform, l2.dep_platform)
    assert tr.platform_known and not tr.same_platform
    view = service.trip_view(svc, trip.trip_id)
    assert view["latest"] is not None  # evaluated straight away
    assert "RAILRADAR_API_KEY" not in json.dumps(view) and "test-key" not in json.dumps(view)


def test_poller_feeds_real_status_and_respects_the_cadence(rr, monkeypatch):
    svc, fake = rr
    trip = service.create_trip(svc, REAL_TRIP)
    t0 = combine(D1, "00:40")
    out = service.poll_real_trains(svc, t0)
    assert out["polled"] == 1
    obs = svc.repo.observations(trip.leg1.feed_key)
    assert obs[-1].source == "RailRadar (unofficial)" and obs[-1].delay_min == 10
    snaps = svc.repo.snapshots(trip.trip_id)
    assert snaps[-1]["last_reported_delay"] == 10

    used = svc.railradar.used()
    assert service.poll_real_trains(svc, t0 + timedelta(minutes=5))["polled"] == 0  # every 15 min only
    assert svc.railradar.used() == used

    fake.live = live(55, f"{D1}T05:50:00+05:30", arrived=False)
    real_time = time.time
    monkeypatch.setattr("fogmode.railradar.time.time", lambda: real_time() + 3600)  # the 10-min cache expires
    service.poll_real_trains(svc, combine(D1, "05:55"))
    assert svc.repo.observations(trip.leg1.feed_key)[-1].delay_min == 55


def test_poller_stays_quiet_outside_the_trip_window(rr):
    svc, fake = rr
    service.create_trip(svc, REAL_TRIP)
    before = len(fake.calls)
    assert service.poll_real_trains(svc, combine(D0, "12:00"))["polled"] == 0
    assert len(fake.calls) == before


def test_cache_and_monthly_budget(rr):
    svc, fake = rr
    client = svc.railradar
    client.schedule("99001")
    client.schedule("99001")
    assert sum("/trains/99001" in c and "live" not in c for c in fake.calls) == 1  # second one from cache
    svc.table.put({"pk": "RAILRADAR#QUOTA", "sk": client._month(), "type": "quota", "count": QUOTA_LIMIT})
    assert client.schedule("99001")["trainNumber"] == "99001"  # cached copies still work
    with pytest.raises(QuotaExceeded):
        client.schedule("99003")
    assert client.status()["remaining"] == 0


def test_parse_live_marks_arrival():
    now = combine(D1, "07:00")
    o = parse_live(live(38, f"{D1}T06:58:00+05:30", arrived=True)["data"], f"99001#{D0}", "LKO", now)
    assert o.arrived and o.delay_min == 38 and o.reported_at.tzinfo is not None
    assert o.reported_at.astimezone(IST).strftime("%H:%M") == "06:58"
    assert parse_live({"route": []}, "k", "LKO", now) is None


def test_repr_hides_the_key(rr):
    svc, _ = rr
    assert "test-key" not in repr(svc.railradar)


# The shapes RailRadar's API actually returns (checked against the live API, Dec 2026). TEST DATA:
# invented train numbers, not real schedules.
DAILY = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
REAL_SHAPE_BETWEEN = {"success": True, "data": {"trains": [
    {"train": {"number": "99011", "name": "Test Daily Mail", "runDays": DAILY},
     "from": {"code": "NDLS", "departure": "22:00", "day": 1}, "to": {"code": "LKO", "arrival": "06:40", "day": 2}},
    {"train": {"number": "99013", "name": "Test Weekend Express", "runDays": ["sat", "sun"]},
     "from": {"code": "NDLS", "departure": "11:25", "day": 1}, "to": {"code": "LKO", "arrival": "18:40", "day": 1}},
]}}
REAL_SHAPE_SCHEDULE = {"success": True, "data": {"train": {"number": "99011", "name": "Test Daily Mail"}, "route": [
    {"station": {"code": "NDLS", "name": "New Delhi"}, "isHalt": True, "platform": "12", "departure": "22:00",
     "departureDay": 1},
    {"station": {"code": "CSB", "name": "Shivaji Bridge"}, "isHalt": False, "arrival": "22:02", "arrivalDay": 1,
     "departure": "22:02", "departureDay": 1},
    {"station": {"code": "LKO", "name": "Lucknow Charbagh"}, "isHalt": True, "platform": "1", "arrival": "06:40",
     "arrivalDay": 2},
]}}


def test_real_response_shapes():
    from datetime import date

    from fogmode.railradar import RailRadarTimetable, _between_leg

    rows = REAL_SHAPE_BETWEEN["data"]["trains"]
    monday = date(2026, 12, 21)
    daily = _between_leg(rows[0], "NDLS", "LKO", monday)
    assert daily.train_no == "99011" and daily.train_name == "Test Daily Mail"
    assert daily.sched_arr == combine("2026-12-22", "06:40")  # next morning
    assert _between_leg(rows[1], "NDLS", "LKO", monday) is None  # does not run on Mondays

    class Client:
        table = type("T", (), {"put": lambda self, item: None, "get": lambda self, pk, sk: None})()

        def schedule(self, no):
            return REAL_SHAPE_SCHEDULE["data"]

    tt = RailRadarTimetable(Client())
    e = tt.entry("99011", "NDLS", "LKO")
    assert (e.name, e.dep_platform, e.arr_platform, e.arr_day_offset) == ("Test Daily Mail", "12", "1", 1)
    with pytest.raises(Exception, match="does not stop"):
        tt.entry("99011", "CSB", "LKO")  # passes Shivaji Bridge without stopping


def test_check_a_connection_on_real_trains(rr):
    svc, fake = rr
    r = service.check_connection(svc, "ndls", "lko", "gkp", D0, "99001", "normal", "railradar")
    assert r["leg1"]["train_no"] == "99001" and r["station"]["code"] == "LKO"
    assert [o["train_no"] for o in r["options"]][:1] == ["99003"]
    assert all(0 <= o["p_fog"] <= 1 and o["verdict"] in ("safe", "tight", "risky") for o in r["options"])
    used = len(fake.calls)
    service.check_connection(svc, "NDLS", "LKO", "GKP", D0, "99001", "luggage", "railradar")
    assert len(fake.calls) == used  # a second check (another luggage choice) comes from the cache
