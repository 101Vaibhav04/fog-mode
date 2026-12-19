"""How good are Fog Mode's alerts? Scoreboard against a naive alerter, and calibration.

    python -m fogmode.evaluation              # scoreboard + calibration on 400 random fog nights
    python -m fogmode.evaluation --nights 1000

Everything here runs the pure engine directly (no storage, no event bus) so it is fast enough
to simulate hundreds of nights. `run_fogmode` mirrors the bookkeeping in service.evaluate_trip;
a test checks both give identical alerts on the demo scenarios.
"""

from __future__ import annotations

import argparse
import json
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any

from . import engine
from .engine import DEFAULT_PARAMS, Params
from .models import AlertKind, FogForecast, Leg, Observation, State, Station
from .scenarios import SCENARIOS
from .timeutil import add_minutes, combine, fmt_dt, minutes_between
from .weather import DEMO_VISIBILITY, simulated_forecast

RISK_KINDS = (AlertKind.AT_RISK, AlertKind.LIKELY_MISSED)
USEFUL_LEAD_MIN = 10  # a warning that comes later than this before departure is too late to act on

LKO = Station("LKO", "Lucknow Charbagh", 8, 15, 25, 9)


@dataclass
class Night:
    """One simulated journey: the reports Fog Mode would see, and what really happened."""

    name: str
    leg1: Leg
    leg2: Leg
    station: Station
    reports: list[Observation]
    actual_delay: float
    actual_transfer: float
    check_times: list[datetime]
    mobility: str = "normal"
    meta: dict[str, Any] = field(default_factory=dict)
    fog: FogForecast | None = None  # the forecast Fog Mode would have seen (not the truth)

    @property
    def missed(self) -> bool:
        return self.actual_delay + self.actual_transfer > minutes_between(self.leg1.sched_arr, self.leg2.sched_dep)

    @property
    def gap(self) -> float:
        return minutes_between(self.leg1.sched_arr, self.leg2.sched_dep)


@dataclass
class Run:
    policy: str
    messages: list[tuple[datetime, str]]  # (time, kind) for every message the traveller received
    predictions: list[tuple[float, float]] = field(default_factory=list)  # (minutes to departure, p_miss)

    def risk_alert_times(self) -> list[datetime]:
        return [t for t, k in self.messages if k in RISK_KINDS]


# ---- policies ---------------------------------------------------------------------------------------


def run_fogmode(night: Night, params: Params = DEFAULT_PARAMS, use_forecast: bool = True, **options: Any) -> Run:
    options.setdefault("fog", night.fog if use_forecast else None)
    state, last_alerts, active = State.ON_TRACK, {}, False
    run = Run("fogmode", [])
    for now in night.check_times:
        visible = [o for o in night.reports if o.reported_at <= now]
        ev = engine.evaluate(
            leg1=night.leg1, leg2=night.leg2, obs1=visible, obs2=[], station=night.station,
            mobility=night.mobility, prev_state=state, last_alerts=last_alerts, risk_alert_active=active,
            candidates=[], now=now, params=params, **options,
        )
        if ev.state not in State.TERMINAL:
            run.predictions.append((ev.minutes_to_connection, ev.p_miss))
        state = ev.state
        if ev.alert_kind:
            run.messages.append((now, ev.alert_kind))
            last_alerts[ev.alert_kind] = fmt_dt(now)
            if ev.alert_kind in RISK_KINDS:
                active = True
            elif ev.alert_kind in (AlertKind.ALL_CLEAR, AlertKind.CONNECTED):
                active = False
        if state in State.TERMINAL:
            break
    return run


def run_naive(night: Night) -> Run:
    """The obvious rule: alert whenever the latest reported delay is bigger than the buffer."""
    buffer = night.gap - night.station.transfer_typical
    alerting = False
    run = Run("naive", [])
    for now in night.check_times:
        if now >= night.leg2.sched_dep:
            break
        visible = [o for o in night.reports if o.reported_at <= now]
        if visible and visible[-1].arrived:
            break
        delay = max(visible, key=lambda o: o.reported_at).delay_min if visible else 0.0
        if delay > buffer and not alerting:
            run.messages.append((now, AlertKind.AT_RISK))
            alerting = True
        elif delay <= buffer and alerting:
            run.messages.append((now, AlertKind.ALL_CLEAR))
            alerting = False
    return run


# ---- metrics ----------------------------------------------------------------------------------------


def score(night: Night, run: Run) -> dict[str, Any]:
    alerts = run.risk_alert_times()
    dep2 = night.leg2.sched_dep
    lead = minutes_between(alerts[0], dep2) if alerts else None
    interim = [k for _, k in run.messages if k not in (AlertKind.MISSED, AlertKind.CONNECTED)]
    return {
        "missed": night.missed,
        "messages": len(interim),
        "risk_alerts": len(alerts),
        "flip_flops": sum(1 for k in interim if k == AlertKind.ALL_CLEAR),
        "warned": bool(alerts) and lead is not None and lead >= USEFUL_LEAD_MIN,
        "lead_min": None if lead is None else round(lead),
        "false_alarm": (not night.missed) and bool(alerts),
    }


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    missed = [r for r in rows if r["missed"]]
    made = [r for r in rows if not r["missed"]]
    leads = sorted(r["lead_min"] for r in missed if r["warned"])
    return {
        "trips": len(rows),
        "missed_trips": len(missed),
        "warned_in_time_pct": _pct(sum(r["warned"] for r in missed), len(missed)),
        "false_alarm_pct": _pct(sum(r["false_alarm"] for r in made), len(made)),
        "messages_per_trip": round(sum(r["messages"] for r in rows) / max(1, len(rows)), 2),
        "flip_flops_per_trip": round(sum(r["flip_flops"] for r in rows) / max(1, len(rows)), 2),
        "median_lead_min": leads[len(leads) // 2] if leads else None,
    }


def _pct(n: int, d: int) -> float | None:
    return None if d == 0 else round(100 * n / d, 1)


def calibration(runs: list[tuple[Night, Run]], bins: int = 10) -> dict[str, Any]:
    """Reliability of P(miss): in each bin of predictions, how often was the connection really missed?"""
    buckets = [[0, 0.0, 0] for _ in range(bins)]  # count, sum predicted, actual misses
    brier, n = 0.0, 0
    base = sum(night.missed for night, _ in runs) / max(1, len(runs))
    brier_base = 0.0
    for night, run in runs:
        y = 1.0 if night.missed else 0.0
        for _, p in run.predictions:
            b = min(bins - 1, int(p * bins))
            buckets[b][0] += 1
            buckets[b][1] += p
            buckets[b][2] += y
            brier += (p - y) ** 2
            brier_base += (base - y) ** 2
            n += 1
    table = [
        {
            "bin": f"{i * 100 // bins}–{(i + 1) * 100 // bins}%",
            "count": c,
            "predicted_pct": round(100 * s / c, 1) if c else None,
            "observed_pct": round(100 * m / c, 1) if c else None,
        }
        for i, (c, s, m) in enumerate(buckets)
    ]
    weighted_gap = sum(abs(r["predicted_pct"] - r["observed_pct"]) * r["count"] for r in table if r["count"])
    return {
        "bins": table,
        "predictions": n,
        "brier": round(brier / n, 4) if n else None,
        "brier_baseline": round(brier_base / n, 4) if n else None,
        "skill_pct": round(100 * (1 - brier / brier_base), 1) if n and brier_base else None,
        "mean_abs_gap_pct": round(weighted_gap / n, 1) if n else None,
    }


# ---- nights -----------------------------------------------------------------------------------------


def _legs(gap_min: float, arr_platform: str | None = "1", dep_platform: str | None = "6") -> tuple[Leg, Leg]:
    leg1 = Leg(1, "92411", "Fogline Express", "NDLS", "LKO", "2026-12-20",
               combine("2026-12-20", "22:15"), combine("2026-12-21", "06:20"),
               arr_platform=arr_platform, feed_key="92411#sim")
    dep = add_minutes(leg1.sched_arr, gap_min)
    leg2 = Leg(2, "93505", "Connecting train", "LKO", "GKP", dep.date().isoformat(), dep,
               add_minutes(dep, 300), dep_platform=dep_platform, feed_key="93505#sim")
    return leg1, leg2


def _checks(leg1: Leg, leg2: Leg, start_t: int = -180, step: int = 10) -> list[datetime]:
    out, t = [], start_t
    while True:
        now = add_minutes(leg1.sched_arr, t)
        out.append(now)
        if now > leg2.sched_dep + timedelta(minutes=30):
            return out
        t += step


def scenario_night(key: str, gap_min: float = 55) -> Night:
    """The demo scenarios as nights (same reports the simulator would publish)."""
    sc = SCENARIOS[key]
    leg1, leg2 = _legs(gap_min)
    b = max(10.0, gap_min - LKO.transfer_typical)
    arrival_t = sc.final_factor * b
    reports = [
        Observation(leg1.feed_key, add_minutes(leg1.sched_arr, p.t), round(p.factor * b), p.source)
        for p in sc.points
        if p.t < arrival_t
    ]
    reports.append(Observation(leg1.feed_key, add_minutes(leg1.sched_arr, arrival_t), round(arrival_t),
                               "station board", "LKO", arrived=True))
    window_start = add_minutes(leg1.sched_arr, -180)
    checks = sorted(set(_checks(leg1, leg2)) | {o.reported_at for o in reports if o.reported_at >= window_start})
    fog = simulated_forecast(DEMO_VISIBILITY[key], fmt_dt(leg1.sched_arr)[:16]) if key in DEMO_VISIBILITY else None
    return Night(key, leg1, leg2, LKO, reports, round(arrival_t), LKO.transfer_typical, checks, fog=fog)


def random_night(rng: random.Random, i: int) -> Night:
    """A randomised fog night: drifting delays, jumps, blackouts, noisy and wrong reports."""
    gap = rng.choice([25, 35, 45, 55, 70, 90, 120])
    platforms = rng.choice([("1", "1"), ("1", "6"), ("1", "6"), (None, "6"), ("3", None)])
    leg1, leg2 = _legs(gap, *platforms)

    foggy = rng.random() < 0.6
    rate = rng.uniform(0.02, 0.18) if foggy else rng.uniform(-0.05, 0.05)  # delay gained per minute
    delay = rng.uniform(0, 15)
    jump_t = rng.randint(-240, -20) if rng.random() < 0.15 else None
    jump = rng.uniform(20, 60)
    recover_t = rng.randint(-200, -40) if rng.random() < 0.15 else None
    report_p = rng.uniform(0.25, 0.9)
    blackout = None
    if rng.random() < 0.4:
        b0 = rng.randint(-240, -40)
        blackout = (b0, b0 + rng.randint(40, 160))
    bad_source_p = rng.uniform(0.0, 0.2)

    reports: list[Observation] = []
    t = -300
    while True:
        if jump_t is not None and t >= jump_t:
            delay += jump
            jump_t = None
        if recover_t is not None and t >= recover_t:
            rate = -abs(rate) * 0.6
            recover_t = None
        delay = max(0.0, delay + rate * 10 + rng.gauss(0, 1.5))
        if t >= delay:  # the train has reached the interchange
            break
        in_blackout = blackout and blackout[0] <= t <= blackout[1]
        if t >= -240 and not in_blackout and rng.random() < report_p:
            if rng.random() < bad_source_p:
                value, source = delay + rng.choice([-1, 1]) * rng.uniform(20, 50), "crowd report"
            else:
                value, source = delay + rng.gauss(0, 3), "station board"
            reports.append(Observation(leg1.feed_key, add_minutes(leg1.sched_arr, t), max(0, round(value)), source))
        t += 10
    actual_delay = round(delay)
    reports.append(Observation(leg1.feed_key, add_minutes(leg1.sched_arr, actual_delay), actual_delay,
                               "station board", "LKO", arrived=True))

    lo, typ, hi = LKO.transfer_min, LKO.transfer_typical, LKO.transfer_max
    if platforms[0] and platforms[0] == platforms[1]:
        transfer = rng.uniform(lo, lo + 3)
    else:
        transfer = rng.triangular(lo, hi, typ)
    checks = sorted(set(_checks(leg1, leg2, start_t=-240)) | {o.reported_at for o in reports})
    return Night(f"night-{i}", leg1, leg2, LKO, reports, actual_delay, transfer, checks,
                 meta={"gap": gap, "foggy": foggy, "blackout": bool(blackout)},
                 fog=_forecast(random.Random(f"fog-{i}-{rate}"), foggy, rate))


def _forecast(rng: random.Random, foggy: bool, rate: float) -> FogForecast:
    """An imperfect forecast: usually tracks how foggy the night really is, sometimes plain wrong."""
    if rng.random() < 0.2:
        visibility = rng.uniform(50, 5000)  # the forecast missed
    elif foggy:
        visibility = max(50.0, 1100 * (1 - rate / 0.2) + rng.gauss(0, 200))  # thicker fog, slower train
    else:
        visibility = rng.uniform(700, 5000)
    return simulated_forecast(round(visibility))


# ---- reports ----------------------------------------------------------------------------------------


def scoreboard(nights: int = 400, seed: int = 7, params: Params = DEFAULT_PARAMS) -> dict[str, Any]:
    scen = []
    for key, sc in SCENARIOS.items():
        night = scenario_night(key)
        fm, nv = score(night, run_fogmode(night, params)), score(night, run_naive(night))
        scen.append({"key": key, "title": sc.title, "missed": night.missed, "fogmode": fm, "naive": nv})

    rng = random.Random(seed)
    sample = [random_night(rng, i) for i in range(nights)]
    fm_runs = [(n, run_fogmode(n, params)) for n in sample]
    nf_runs = [(n, run_fogmode(n, params, use_forecast=False)) for n in sample]
    nv_rows = [score(n, run_naive(n)) for n in sample]
    with_cal, without_cal = calibration(fm_runs), calibration(nf_runs)
    return {
        "scenarios": scen,
        "random": {
            "nights": nights,
            "seed": seed,
            "fogmode": aggregate([score(n, r) for n, r in fm_runs]),
            "naive": aggregate(nv_rows),
        },
        "calibration": with_cal,
        "forecast_effect": {
            "with": {"brier": with_cal["brier"], **aggregate([score(n, r) for n, r in fm_runs])},
            "without": {"brier": without_cal["brier"], **aggregate([score(n, r) for n, r in nf_runs])},
            "note": "Same nights, with and without the (simulated, sometimes wrong) fog forecast.",
        },
        "definitions": {
            "warned_in_time_pct": (
                f"missed connections that got a risk alert at least {USEFUL_LEAD_MIN} min before departure"
            ),
            "false_alarm_pct": "connections that were made, but the traveller was still sent a risk alert",
            "messages_per_trip": "alerts and all-clears sent before the outcome",
            "flip_flops_per_trip": "times an alert was taken back with an all-clear",
            "median_lead_min": "how long before departure the first warning arrived (missed connections)",
        },
    }


@lru_cache(maxsize=4)
def cached_scoreboard(nights: int = 400, seed: int = 7) -> dict[str, Any]:
    return scoreboard(nights, seed)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--nights", type=int, default=400)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    sb = scoreboard(args.nights, args.seed)
    if args.json:
        print(json.dumps(sb, indent=2))
        return 0
    print(f"{'scenario':<22}{'':>8} {'msgs':>5} {'flips':>5} {'lead':>6} {'false alarm':>12}")
    for s in sb["scenarios"]:
        for pol in ("naive", "fogmode"):
            r = s[pol]
            print(f"{s['title'] if pol == 'naive' else '':<22}{pol:>8} {r['messages']:>5} {r['flip_flops']:>5} "
                  f"{str(r['lead_min']) if r['lead_min'] is not None else '-':>6} {str(r['false_alarm']):>12}")
    print(f"\n{sb['random']['nights']} random fog nights (seed {sb['random']['seed']}):")
    for pol in ("naive", "fogmode"):
        print(f"  {pol:>8}: {sb['random'][pol]}")
    fe = sb["forecast_effect"]
    print(f"\nFog forecast: Brier {fe['without']['brier']} -> {fe['with']['brier']}, false alarms "
          f"{fe['without']['false_alarm_pct']}% -> {fe['with']['false_alarm_pct']}%")
    c = sb["calibration"]
    print(f"\nCalibration over {c['predictions']} predictions: Brier {c['brier']} "
          f"(always-guess-the-average {c['brier_baseline']}, skill {c['skill_pct']}%), "
          f"mean gap {c['mean_abs_gap_pct']} pts")
    for b in c["bins"]:
        print(f"  {b['bin']:>8}  n={b['count']:>5}  predicted {b['predicted_pct']}  observed {b['observed_pct']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

