"""Cost per journey: the estimate counts real operations and leaves the running services alone."""

from fogmode import config
from fogmode.adapters.local import LocalTable
from fogmode.cost import CountingTable, estimate, measure


def test_counting_table_counts_capacity_units():
    t = CountingTable(LocalTable())
    t.put({"pk": "A", "sk": "1", "blob": "x" * 2000})  # ~2 KB -> 2 WRU
    t.get("A", "1")
    t.query("A")
    t.get("A", "missing")
    assert t.wru == 2
    assert t.rru == 1.5  # three eventually consistent reads, each under 4 KB
    assert t.ops["put"] == 1 and t.ops["get"] == 2


def test_measure_counts_a_journey():
    m = measure("creeping_delay")
    assert m["scheduler"] > 5  # checks every 10 simulated minutes
    assert m["eventbridge"] >= 1  # at least the risk change
    assert m["sns"] >= 1  # the at-risk alert went out
    assert m["lambda"] > m["scheduler"]
    assert m["wru"] > 0 and m["rru"] > 0


def test_estimate_shape_and_scale():
    est = estimate()
    assert est["estimate"] is True
    assert 0 < est["total_usd"] < 0.01  # well under a cent per journey
    assert len(est["headline"]) == 3
    assert {"service", "unit", "count", "price", "cost_usd"} <= set(est["items"][0])
    assert "not a bill" in est["assumptions"]


def test_estimate_restores_running_services():
    svc = config.build_local()
    config.set_services(svc)
    try:
        measure("on_time")
        assert config._services is svc
    finally:
        config.set_services(None)


def test_cost_endpoint(svc):
    from fogmode.handlers import api

    resp = api.handler({"httpMethod": "GET", "path": "/api/cost", "queryStringParameters": None, "body": None})
    assert resp["statusCode"] == 200
    assert config._services is svc  # the running services survive the measurement
