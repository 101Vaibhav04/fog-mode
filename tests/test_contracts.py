"""Port contracts. Every adapter, local and AWS (DynamoDB via moto), must pass these.

To add an adapter, append a factory to the relevant list.
"""

from datetime import timedelta

import pytest

from fogmode.adapters.local import LocalEventBus, LocalScheduler, LocalTable
from fogmode.events import TRIP_CHECK_DUE
from fogmode.timeutil import now_ist

TABLES = ["local-memory", "local-json", "dynamodb"]


@pytest.fixture(params=TABLES)
def table(request, tmp_path, monkeypatch):
    if request.param == "local-memory":
        yield LocalTable()
    elif request.param == "local-json":
        yield LocalTable(tmp_path / "db.json")
    else:  # the AWS adapter, against moto's in-memory DynamoDB
        pytest.importorskip("moto")
        from aws_fakes import fake_aws, make_table

        with fake_aws(monkeypatch):
            yield make_table()


def test_put_get_delete(table):
    table.put({"pk": "A", "sk": "1", "x": 1})
    assert table.get("A", "1")["x"] == 1
    table.put({"pk": "A", "sk": "1", "x": 2})
    assert table.get("A", "1")["x"] == 2
    table.delete("A", "1")
    assert table.get("A", "1") is None


def test_put_if_absent_is_idempotent(table):
    assert table.put_if_absent({"pk": "A", "sk": "1", "x": 1})
    assert not table.put_if_absent({"pk": "A", "sk": "1", "x": 2})
    assert table.get("A", "1")["x"] == 1


def test_query_prefix_order_and_limit(table):
    for sk in ["RISK#2", "RISK#1", "RISK#3", "ALERT#1"]:
        table.put({"pk": "T", "sk": sk})
    table.put({"pk": "U", "sk": "RISK#9"})
    assert [i["sk"] for i in table.query("T", "RISK#")] == ["RISK#1", "RISK#2", "RISK#3"]
    assert [i["sk"] for i in table.query("T", "RISK#", reverse=True, limit=1)] == ["RISK#3"]
    assert len(table.query("T")) == 4


def test_index_query(table):
    table.put({"pk": "TRIP#a", "sk": "LEG#1", "gsi1pk": "FEED#x", "gsi1sk": "a"})
    table.put({"pk": "TRIP#b", "sk": "LEG#1", "gsi1pk": "FEED#x", "gsi1sk": "b"})
    table.put({"pk": "TRIP#c", "sk": "LEG#1", "gsi1pk": "FEED#y", "gsi1sk": "c"})
    assert [i["gsi1sk"] for i in table.query_index("FEED#x")] == ["a", "b"]


def test_returned_items_are_copies(table):
    table.put({"pk": "A", "sk": "1", "nested": {"v": 1}})
    item = table.get("A", "1")
    item["nested"]["v"] = 99
    assert table.get("A", "1")["nested"]["v"] == 1


def test_json_table_persists(tmp_path):
    LocalTable(tmp_path / "db.json").put({"pk": "A", "sk": "1"})
    assert LocalTable(tmp_path / "db.json").get("A", "1") is not None


def test_bus_delivers_in_order_and_queues_nested_events():
    bus = LocalEventBus(raise_errors=True)
    seen = []

    def first(ev, ctx):
        seen.append(("first", ev["detail"]["n"]))
        if ev["detail"]["n"] == 1:
            bus.publish("B", {"n": 2})
        seen.append(("first-done", ev["detail"]["n"]))

    bus.subscribe("A", first)
    bus.subscribe("B", lambda ev, ctx: seen.append(("second", ev["detail"]["n"])))
    bus.publish("A", {"n": 1})
    assert seen == [("first", 1), ("first-done", 1), ("second", 2)]
    assert bus.history[0]["source"] == "fogmode" and bus.history[0]["detail-type"] == "A"


def test_scheduler_emits_until_expiry():
    bus = LocalEventBus(raise_errors=True)
    got = []
    bus.subscribe(TRIP_CHECK_DUE, lambda ev, ctx: got.append(ev["detail"]["trip_id"]))
    sched = LocalScheduler(bus)
    now = now_ist()
    sched.schedule_trip_checks("t1", now + timedelta(minutes=5))
    sched.schedule_trip_checks("t2", now - timedelta(minutes=1))
    assert sched.tick(now) == 1
    assert got == ["t1"]
    sched.cancel_trip_checks("t1")
    assert sched.tick(now) == 0
