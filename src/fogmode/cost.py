"""What one watched journey would cost on AWS: an estimate, not a bill.

Replays demo journeys on the local stack with counters on every port (table reads and
writes, bus events, handler runs, notifications), then prices the counts with on-demand
list prices. The prices below are assumptions written down here (us-east-1 style list
prices, before free tier); check the AWS pricing pages before quoting them.

    python -m fogmode.cost
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from functools import lru_cache
from typing import Any

from . import config, service
from .config import build_local, set_services
from .events import TRIP_CHECK_DUE
from .replay import DEFAULT_TRIP
from .scenarios import SCENARIOS
from .weather import NoWeather

# USD, on-demand, before free tier. Assumptions: see the module docstring.
PRICES = {
    "lambda_request": 0.20 / 1e6,
    "lambda_gb_second": 0.0000166667,
    "eventbridge_event": 1.00 / 1e6,
    "scheduler_invocation": 1.00 / 1e6,
    "dynamodb_wru": 0.625 / 1e6,
    "dynamodb_rru": 0.125 / 1e6,
    "sns_publish": 0.50 / 1e6,
    "sns_email": 2.00 / 1e5,
    "api_request": 1.00 / 1e6,
}
LAMBDA_MEMORY_GB = 0.128  # 128 MB functions
LAMBDA_AVG_SECONDS = 0.2  # assumed average run, billed per ms
PAGE_VIEWS = 20  # assumed: the traveller opens the trip page about 20 times
CHECK_EVERY_MIN = 10  # the scheduler checks a watched trip every 10 minutes, as in the demo


def _size(item: dict[str, Any]) -> int:
    return len(json.dumps(item, default=str).encode("utf-8"))


class CountingTable:
    """Wraps a Table and counts DynamoDB capacity units (eventually consistent reads)."""

    def __init__(self, inner: Any):
        self.inner = inner
        self.wru = 0
        self.rru = 0.0
        self.ops: Counter[str] = Counter()

    def _write(self, op: str, item: dict[str, Any] | None) -> None:
        self.ops[op] += 1
        self.wru += max(1, math.ceil(_size(item) / 1024)) if item else 1

    def _read(self, op: str, items: list[dict[str, Any]]) -> None:
        self.ops[op] += 1
        self.rru += 0.5 * max(1, math.ceil(sum(_size(i) for i in items) / 4096))

    def put(self, item):
        self._write("put", item)
        return self.inner.put(item)

    def put_if_absent(self, item):
        self._write("put_if_absent", item)
        return self.inner.put_if_absent(item)

    def get(self, pk, sk):
        item = self.inner.get(pk, sk)
        self._read("get", [item] if item else [])
        return item

    def query(self, pk, sk_prefix="", *, reverse=False, limit=None):
        items = self.inner.query(pk, sk_prefix, reverse=reverse, limit=limit)
        self._read("query", items)
        return items

    def query_index(self, gsi1pk, *, reverse=False, limit=None):
        items = self.inner.query_index(gsi1pk, reverse=reverse, limit=limit)
        self._read("query_index", items)
        return items

    def delete(self, pk, sk):
        self._write("delete", None)
        return self.inner.delete(pk, sk)


def _instrument(svc) -> dict[str, Any]:
    counts: dict[str, Any] = {"events": Counter(), "handler_runs": 0, "notifications": 0}
    table = CountingTable(svc.table)
    svc.table = table
    svc.repo.table = table

    bus = svc.bus
    for detail_type, handlers in bus._routes.items():
        def wrap(h):
            def run(event, context):
                counts["handler_runs"] += 1
                return h(event, context)
            return run
        bus._routes[detail_type] = [wrap(h) for h in handlers]
    publish = bus.publish

    def counting_publish(detail_type, detail):
        counts["events"][detail_type] += 1
        return publish(detail_type, detail)

    bus.publish = counting_publish

    send = svc.notifier.send

    def counting_send(*args, **kwargs):
        counts["notifications"] += 1
        return send(*args, **kwargs)

    svc.notifier.send = counting_send
    counts["table"] = table
    return counts


def measure(scenario: str) -> dict[str, float]:
    """Run one demo journey and return the AWS-shaped operation counts."""
    previous = config._services  # the API calls this inside a running server: put its services back
    svc = build_local(raise_errors=True)
    svc.weather, svc.railradar = NoWeather(), None  # offline: count our own operations only
    set_services(svc)
    try:
        counts = _instrument(svc)
        t = service.create_trip(svc, {**DEFAULT_TRIP, "scenario": scenario, "contact": "traveller@example.com"})
        service.sim_run(svc, t.trip_id)
        for _ in range(PAGE_VIEWS):
            service.trip_view(svc, t.trip_id)
    finally:
        set_services(previous)
    table: CountingTable = counts["table"]
    checks = counts["events"][TRIP_CHECK_DUE]
    other_events = sum(n for k, n in counts["events"].items() if k != TRIP_CHECK_DUE)
    api = 1 + PAGE_VIEWS  # create the trip, then page views
    lambdas = counts["handler_runs"] + api
    return {
        "scheduler": checks,
        "eventbridge": other_events,
        "lambda": lambdas,
        "lambda_gb_s": lambdas * LAMBDA_MEMORY_GB * LAMBDA_AVG_SECONDS,
        "wru": table.wru,
        "rru": table.rru,
        "sns": counts["notifications"],
        "api": api,
    }


def _money(x: float) -> str:
    return f"${x:.6f}" if x < 0.01 else f"${x:.4f}"


@lru_cache(maxsize=1)
def estimate() -> dict[str, Any]:
    runs = [measure(key) for key in sorted(SCENARIOS)]
    avg = {k: sum(r[k] for r in runs) / len(runs) for k in runs[0]}
    p = PRICES
    rows = [
        ("Lambda", "invocations (handlers + API)", avg["lambda"], "$0.20 per million",
         avg["lambda"] * p["lambda_request"]),
        ("Lambda", f"compute, GB-seconds ({int(LAMBDA_MEMORY_GB * 1000)} MB, {LAMBDA_AVG_SECONDS}s each)",
         avg["lambda_gb_s"], "$0.0000167 per GB-s", avg["lambda_gb_s"] * p["lambda_gb_second"]),
        ("EventBridge Scheduler", f"trip checks (every {CHECK_EVERY_MIN} min)", avg["scheduler"], "$1 per million",
         avg["scheduler"] * p["scheduler_invocation"]),
        ("EventBridge", "custom events (status updates, risk changes)", avg["eventbridge"], "$1 per million",
         avg["eventbridge"] * p["eventbridge_event"]),
        ("DynamoDB", "write request units", avg["wru"], "$0.625 per million", avg["wru"] * p["dynamodb_wru"]),
        ("DynamoDB", "read request units (eventually consistent)", avg["rru"], "$0.125 per million",
         avg["rru"] * p["dynamodb_rru"]),
        ("SNS", "alerts by email (publish + delivery)", avg["sns"], "$0.50/M publish + $2 per 100k emails",
         avg["sns"] * (p["sns_publish"] + p["sns_email"])),
        ("API Gateway", f"HTTP API requests (create + {PAGE_VIEWS} page views)", avg["api"], "$1 per million",
         avg["api"] * p["api_request"]),
    ]
    total = sum(r[4] for r in rows)
    per_10k = total * 10_000
    biggest = max(rows, key=lambda r: r[4])
    return {
        "estimate": True,
        "journeys_measured": len(runs),
        "total_usd": total,
        "note": f"estimate · average of {len(runs)} demo journeys",
        "headline": [
            {"label": "Per journey", "value": _money(total), "sub": "before the AWS free tier"},
            {"label": "10,000 journeys", "value": f"${per_10k:.2f}", "sub": "same assumptions"},
            {"label": "Biggest cost", "value": biggest[0], "sub": biggest[1]},
        ],
        "items": [
            {"service": s, "unit": u, "count": f"{c:,.1f}" if c % 1 else f"{int(c):,}", "price": pr,
             "cost_usd": _money(cost)}
            for s, u, c, pr, cost in rows
        ],
        "assumptions": (
            "Counted by replaying demo journeys on the local stack with a counter on every table read and "
            "write, event, handler run and alert, then priced with on-demand list prices before free tier. "
            f"Assumed: 128 MB Lambdas running {LAMBDA_AVG_SECONDS}s, {PAGE_VIEWS} page views per trip, email "
            "alerts. Text messages cost far more per message and vary by country, so they are not included. "
            "An estimate, not a bill."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    est = estimate()
    print(f"Estimated AWS cost per watched journey ({est['note']}):")
    for item in est["items"]:
        print(f"  {item['service']:<22} {item['unit']:<52} {item['count']:>8}  {item['cost_usd']}")
    print(f"  {'total':<75} {_money(est['total_usd'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
