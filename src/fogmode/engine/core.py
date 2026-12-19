"""Estimation core: how late will leg 1 be, how long will the change take, how likely is a miss.

Pure functions, no I/O. All times are in minutes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from ..models import Observation, Station
from ..timeutil import minutes_between


@dataclass(frozen=True)
class Params:
    # Arrival uncertainty (sigma, minutes)
    base_sigma: float = 4.0
    stale_sigma_per_min: float = 0.35  # each minute without news adds this much doubt
    horizon_sigma_per_min: float = 0.06  # the further away arrival is, the less we know
    max_sigma: float = 60.0
    # Delay trend
    drift_min: float = -0.2  # min of delay gained per minute (negative = recovering)
    drift_max: float = 0.5
    drift_lookback_min: float = 90.0
    trend_weight: float = 0.5  # how much of the trend we project forward ...
    trend_horizon_min: float = 60.0  # ... and how far
    # In winter, delays tend to keep growing until arrival. Tuned on simulated nights (see evaluation.py).
    expected_growth_per_min: float = 0.02
    growth_horizon_min: float = 240.0  # ... over at most this much of the remaining journey
    # Fog forecast (severity 0..1): scales the growth and blackout priors by 1 + fog_effect * (severity - 0.5),
    # so a clear forecast lowers them and dense fog raises them. No forecast: factor 1 (the average night).
    fog_effect: float = 1.2
    # Patchy data
    fog_prior_rate: float = 0.15  # during a blackout, assume fog adds 9 min per hour at least
    blackout_after_min: float = 20.0
    max_extrapolation_min: float = 150.0
    conflict_window_min: float = 30.0
    conflict_spread_min: float = 15.0
    fresh_min: float = 15.0
    agree_tolerance_min: float = 10.0
    # Leg 2 being late helps, but only count part of it
    leg2_delay_credit: float = 0.5
    leg2_fresh_min: float = 30.0
    # State machine thresholds (enter / exit = hysteresis)
    enter_watch: float = 0.35
    enter_at_risk: float = 0.6
    enter_likely: float = 0.9
    exit_watch: float = 0.2
    exit_at_risk: float = 0.4
    exit_likely: float = 0.75
    cooldown_min: float = 20.0
    deadline_window_min: float = 60.0  # alert on low-confidence data once this close to departure
    deadline_at_risk: float = 0.45  # ... and at a lower risk, because time to act is running out
    # Learning from travellers and sources
    transfer_prior_weight: float = 5.0  # the timetable's change time counts like this many traveller reports
    default_trust: float = 0.5  # a source we know nothing about
    # Alternatives
    alt_horizon_h: float = 10.0
    alt_max: int = 3
    alt_max_p_miss: float = 0.5
    mobility: tuple[tuple[str, float], ...] = (("normal", 1.0), ("luggage", 1.3), ("assisted", 1.6))

    def mobility_factor(self, profile: str) -> float:
        return dict(self.mobility).get(profile, 1.0)


DEFAULT_PARAMS = Params()


@dataclass
class ArrivalEstimate:
    delay_min: float  # best estimate of arrival delay at the interchange
    sigma_min: float  # uncertainty (1 standard deviation)
    staleness_min: float | None  # minutes since the last report (None: no reports)
    n_obs: int
    last_reported_delay: float | None = None
    drift: float = 0.0  # minutes of delay gained per minute
    extrapolated_min: float = 0.0  # delay added because the last report is old
    trend_min: float = 0.0  # delay added by projecting the trend forward
    conflicting: bool = False
    conflict_values: tuple[float, ...] = ()
    conflict_sources: tuple[str, ...] = ()
    conflict_trust: tuple[float, ...] = ()  # how reliable each disagreeing source has been
    confident: bool = False
    arrived: bool = False
    not_departed: bool = False
    running_without_data: bool = False
    overdue: bool = False  # past due with no arrival report
    growth_min: float = 0.0  # delay expected to build up before arrival (winter prior)
    fog_factor: float = 1.0  # how much the fog forecast scaled the priors


@dataclass
class TransferEstimate:
    mean_min: float
    sigma_min: float
    min_min: float
    max_min: float
    platform_known: bool
    same_platform: bool
    factor: float
    reports: int = 0  # traveller reports blended into the estimate
    learned_mean_min: float | None = None


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _slope(points: list[tuple[float, float]]) -> float | None:
    if len(points) < 3:
        return None
    xs = [p[0] for p in points]
    if max(xs) - min(xs) < 10:
        return None
    mx = sum(xs) / len(xs)
    my = sum(p[1] for p in points) / len(points)
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in points) / den


def fog_factor(fog: float | None, p: Params = DEFAULT_PARAMS) -> float:
    if fog is None:
        return 1.0
    return max(0.2, 1.0 + p.fog_effect * (_clamp(fog, 0.0, 1.0) - 0.5))


def _growth(remaining_min: float, p: Params, f: float = 1.0) -> float:
    return f * p.expected_growth_per_min * min(max(0.0, remaining_min), p.growth_horizon_min)


def estimate_arrival(
    sched_dep: datetime,
    sched_arr: datetime,
    observations: list[Observation],
    now: datetime,
    params: Params = DEFAULT_PARAMS,
    fog: float | None = None,
    trust: dict[str, float] | None = None,
) -> ArrivalEstimate:
    """fog: forecast fog severity near the interchange (0..1), or None if unknown.
    trust: how often each source has been right (0..1); used to weigh reports that disagree."""
    trust = trust or {}
    p = params
    ff = fog_factor(fog, p)
    fog_rate = p.fog_prior_rate * ff
    obs = sorted((o for o in observations if o.reported_at <= now), key=lambda o: o.reported_at)

    arrived = [o for o in obs if o.arrived]
    if arrived:
        o = arrived[-1]
        return ArrivalEstimate(
            delay_min=o.delay_min,
            sigma_min=0.0,
            staleness_min=max(0.0, minutes_between(o.reported_at, now)),
            n_obs=len(obs),
            last_reported_delay=o.delay_min,
            confident=True,
            arrived=True,
        )

    if not obs:
        if now <= sched_dep:
            remaining = max(0.0, minutes_between(now, sched_arr))
            sigma = min(p.max_sigma, p.base_sigma + p.horizon_sigma_per_min * remaining)
            growth = _growth(remaining, p, ff)
            return ArrivalEstimate(growth, sigma, None, 0, not_departed=True, growth_min=growth, fog_factor=ff)
        # Running, but we have heard nothing at all: assume fog is costing time.
        elapsed = min(minutes_between(sched_dep, now), p.max_extrapolation_min)
        delay = max(fog_rate * elapsed, minutes_between(sched_arr, now))
        remaining = max(0.0, minutes_between(now, sched_arr + timedelta(minutes=delay)))
        growth = _growth(remaining, p, ff)
        delay += growth
        sigma = p.base_sigma + p.stale_sigma_per_min * elapsed + p.horizon_sigma_per_min * remaining
        return ArrivalEstimate(
            delay_min=delay,
            sigma_min=min(p.max_sigma, sigma),
            staleness_min=None,
            n_obs=0,
            extrapolated_min=delay,
            running_without_data=True,
            overdue=minutes_between(sched_arr, now) > fog_rate * elapsed,
            growth_min=growth,
            fog_factor=ff,
        )

    last = obs[-1]
    staleness = max(0.0, minutes_between(last.reported_at, now))

    # Do the two latest reports agree, disagree, or are they too far apart to compare?
    conflicting = False
    agree = False
    conflict_values: tuple[float, ...] = ()
    conflict_sources: tuple[str, ...] = ()
    conflict_trust: tuple[float, ...] = ()
    diff = 0.0
    if len(obs) >= 2:
        prev = obs[-2]
        if minutes_between(prev.reported_at, last.reported_at) <= p.conflict_window_min:
            diff = abs(last.delay_min - prev.delay_min)
            if diff > p.conflict_spread_min:
                conflicting = True
                conflict_values = (prev.delay_min, last.delay_min)
                conflict_sources = (prev.source, last.source)
                conflict_trust = (trust.get(prev.source, p.default_trust), trust.get(last.source, p.default_trust))
            elif diff <= p.agree_tolerance_min:
                agree = True

    if conflicting:
        # Lean towards the source that has been right more often (an even split if we know neither).
        w1, w2 = conflict_trust
        base_delay = (w1 * conflict_values[0] + w2 * conflict_values[1]) / (w1 + w2)
    else:
        base_delay = last.delay_min

    drift = 0.0
    if not conflicting:
        # Trend over the most recent run of mutually consistent reports (a confirmed jump
        # starts a new run, so a step change is not mistaken for a steep trend).
        run = [last]
        for o in reversed(obs[:-1]):
            if minutes_between(o.reported_at, last.reported_at) > p.drift_lookback_min:
                break
            if abs(run[-1].delay_min - o.delay_min) > p.conflict_spread_min:
                break
            run.append(o)
        pts = [(minutes_between(last.reported_at, o.reported_at), o.delay_min) for o in run]
        s = _slope(pts)
        if s is not None:
            drift = _clamp(s, p.drift_min, p.drift_max)

    # Time since the last report: carry the trend forward, and in a blackout assume fog keeps biting.
    rate = drift
    if staleness > p.blackout_after_min:
        rate = max(drift, fog_rate)
    window = min(staleness, p.max_extrapolation_min)
    extrapolated = rate * window

    trend = 0.0
    if drift > 0 and not conflicting:
        remaining_now = minutes_between(now, sched_arr + timedelta(minutes=base_delay + extrapolated))
        trend = p.trend_weight * drift * _clamp(remaining_now, 0.0, p.trend_horizon_min)

    delay = max(0.0, base_delay + extrapolated + trend)
    # Past its due time with no arrival report: it is at least this late.
    overdue = minutes_between(sched_arr, now)
    is_overdue = overdue > delay
    if is_overdue:
        delay = overdue
    remaining = max(0.0, minutes_between(now, sched_arr + timedelta(minutes=delay)))
    growth = _growth(remaining, p, ff)
    delay += growth
    sigma = (
        p.base_sigma
        + p.stale_sigma_per_min * window
        + p.horizon_sigma_per_min * remaining
        + (diff / 2 if conflicting else 0.0)
    )

    fresh = staleness <= p.fresh_min
    confident = (fresh or (agree and staleness <= 2 * p.fresh_min)) and not conflicting
    return ArrivalEstimate(
        delay_min=delay,
        sigma_min=min(p.max_sigma, sigma),
        staleness_min=staleness,
        n_obs=len(obs),
        last_reported_delay=last.delay_min,
        drift=drift,
        extrapolated_min=extrapolated,
        trend_min=trend,
        conflicting=conflicting,
        conflict_values=conflict_values,
        conflict_sources=conflict_sources,
        conflict_trust=conflict_trust,
        confident=confident,
        overdue=is_overdue,
        growth_min=growth,
        fog_factor=ff,
    )


def estimate_transfer(
    station: Station,
    arr_platform: str | None,
    dep_platform: str | None,
    mobility: str = "normal",
    params: Params = DEFAULT_PARAMS,
    learned: tuple[int, float, float] | None = None,
) -> TransferEstimate:
    """learned: (n, mean, sd) of change times travellers reported here, in light-bag minutes."""
    f = params.mobility_factor(mobility)
    known = bool(arr_platform) and bool(dep_platform)
    same = known and arr_platform == dep_platform
    lo, typ, hi = station.transfer_min, station.transfer_typical, station.transfer_max
    if same:
        mean, sigma = lo, 1.5
    elif known:
        mean, sigma = typ, (hi - lo) / 6
    else:
        # Platform not announced: lean towards the slow end and widen the spread.
        mean, sigma = typ + 0.25 * (hi - typ), (hi - lo) / 4
    n, learned_mean = 0, None
    if learned and learned[0] > 0 and not same:
        n, learned_mean, sd = learned
        k = params.transfer_prior_weight
        mean = (k * mean + n * learned_mean) / (k + n)
        sigma = math.sqrt((k * sigma**2 + n * sd**2) / (k + n))
        lo, hi = min(lo, learned_mean), max(hi, learned_mean)
    return TransferEstimate(mean * f, sigma * f, lo * f, hi * f, known, same, f, n, learned_mean)


def leg2_shift(observations: list[Observation], now: datetime, params: Params = DEFAULT_PARAMS) -> float:
    """Minutes of leg-2 delay we are willing to count on (only part of a fresh report)."""
    obs = [o for o in observations if o.reported_at <= now]
    if not obs:
        return 0.0
    last = max(obs, key=lambda o: o.reported_at)
    if minutes_between(last.reported_at, now) <= params.leg2_fresh_min and last.delay_min > 0:
        return params.leg2_delay_credit * last.delay_min
    return 0.0


def p_miss(slack_min: float, sigma_min: float) -> float:
    """P(actual slack < 0) assuming the slack estimate is normally distributed."""
    if sigma_min <= 0.01:
        return 1.0 if slack_min < 0 else 0.0
    return 0.5 * math.erfc(slack_min / (sigma_min * math.sqrt(2)))
