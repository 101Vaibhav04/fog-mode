"""Replay a demo scenario end to end in memory and print the timeline.

    python -m fogmode.replay creeping_delay
    python -m fogmode.replay --all
"""

from __future__ import annotations

import argparse
import sys

from . import service
from .config import build_local, set_services
from .scenarios import SCENARIOS

DEFAULT_TRIP = {
    "from": "NDLS",
    "via": "LKO",
    "to": "GKP",
    "date": "2026-12-20",
    "leg1_train": "92411",  # Fogline Express 22:15 -> LKO 06:20
    "leg2_train": "93505",  # Purvanchal Intercity 07:15 -> GKP
    "mode": "demo",
}


def run(scenario: str, trip: dict | None = None, quiet: bool = False) -> dict:
    """Run one scenario on a fresh in-memory stack. Returns the final trip view."""
    svc = build_local(raise_errors=True)
    set_services(svc)
    try:
        t = service.create_trip(svc, {**(trip or DEFAULT_TRIP), "scenario": scenario})
        service.sim_run(svc, t.trip_id)
        view = service.trip_view(svc, t.trip_id)
    finally:
        set_services(None)
    if not quiet:
        _print(scenario, view)
    return view


def _print(scenario: str, view: dict) -> None:
    s = SCENARIOS[scenario]
    trip = view["trip"]
    l1, l2 = trip["legs"]
    print(f"\n=== {s.title} ({scenario}) ===  expected: {s.expectation}")
    print(
        f"{l1['train_no']} {l1['from_code']}→{l1['to_code']} arr {l1['sched_arr'][11:16]}  |  "
        f"{l2['train_no']} dep {l2['sched_dep'][11:16]}  |  buffer {view['sim']['buffer_min']:.0f} min"
    )
    print(f"{'time':>5} {'delay':>6} {'±':>4} {'stale':>5} {'P(miss)':>7}  state")
    for h in view["history"]:
        flag = f"  >>> ALERT {h['alert_kind']}" if h.get("alert_kind") else ""
        conf = "" if h["confident"] else " (low confidence)"
        stale = "-" if h["staleness_min"] is None else f"{h['staleness_min']:.0f}"
        print(
            f"{h['at'][11:16]:>5} {h['delay_est_min']:>6.0f} {h['arrival_sigma_min']:>4.0f} {stale:>5} "
            f"{h['p_miss'] * 100:>6.0f}%  {h['state']}{conf}{flag}"
        )
    print(f"final: {trip['state']}  alerts: {[a['kind'] for a in view['alerts']]}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scenario", nargs="?", choices=sorted(SCENARIOS))
    ap.add_argument("--all", action="store_true", help="run every scenario")
    args = ap.parse_args(argv)
    if not args.all and not args.scenario:
        ap.error("give a scenario or --all")
    for key in sorted(SCENARIOS) if args.all else [args.scenario]:
        run(key)
    return 0


if __name__ == "__main__":
    sys.exit(main())
