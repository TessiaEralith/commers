"""Time-dependent activity model used by both backfill and live generation."""

from __future__ import annotations

import math
import random
from datetime import date, datetime, time, timedelta, timezone

# Relative activity by hour (UTC): low at night, peaks around lunch and evening.
HOURLY_WEIGHTS: tuple[float, ...] = (
    0.22, 0.16, 0.13, 0.12, 0.16, 0.25,
    0.42, 0.62, 0.88, 1.05, 1.22, 1.35,
    1.42, 1.32, 1.15, 1.02, 1.00, 1.12,
    1.35, 1.52, 1.40, 1.10, 0.76, 0.45,
)


def activity_multiplier(moment: datetime) -> float:
    """Return a multiplier normalized approximately around 1.0."""
    # Average weight is used as a normalizer, so the configured batch size is
    # the approximate average over a full day, not the overnight volume.
    average = sum(HOURLY_WEIGHTS) / len(HOURLY_WEIGHTS)
    weekday_factor = 1.08 if moment.weekday() in (5, 6) else 1.0
    return (HOURLY_WEIGHTS[moment.hour] / average) * weekday_factor


def sample_time_in_day(rng: random.Random, day: date) -> datetime:
    """Sample a UTC timestamp with realistic intraday seasonality."""
    hour = rng.choices(range(24), weights=HOURLY_WEIGHTS, k=1)[0]
    minute = rng.randrange(60)
    second = rng.randrange(60)
    microsecond = rng.randrange(1000) * 1000
    return datetime.combine(day, time(hour, minute, second, microsecond), tzinfo=timezone.utc)


def daily_trend_factor(day: date, first_day: date) -> float:
    """A mild upward trend from the oldest backfill day to the newest."""
    days = max(0, (day - first_day).days)
    return 1.0 + min(days * 0.012, 0.20)


def backfill_dates(now: datetime, days: int) -> list[date]:
    today = now.astimezone(timezone.utc).date()
    return [today - timedelta(days=offset) for offset in range(days, 0, -1)]


def sample_time_until(rng: random.Random, day: date, end_time: datetime) -> datetime:
    """Sample a seasonality-weighted timestamp in [day start, end_time).

    Used for the current-day historical backfill so it reaches startup time
    without introducing future-dated events. A partial final hour is weighted
    by its actual duration rather than treated as a full hour.
    """
    end_utc = end_time.astimezone(timezone.utc)
    day_start = datetime.combine(day, time.min, tzinfo=timezone.utc)
    day_end = day_start + timedelta(days=1)
    if end_utc <= day_start:
        raise ValueError("end_time must be after the start of day")
    if end_utc >= day_end:
        return sample_time_in_day(rng, day)

    elapsed_seconds = (end_utc - day_start).total_seconds()
    candidate_hours: list[int] = []
    candidate_weights: list[float] = []
    spans: dict[int, float] = {}
    for hour in range(24):
        span = min(3600.0, max(0.0, elapsed_seconds - hour * 3600.0))
        if span > 0:
            candidate_hours.append(hour)
            spans[hour] = span
            candidate_weights.append(HOURLY_WEIGHTS[hour] * span / 3600.0)

    hour = rng.choices(candidate_hours, weights=candidate_weights, k=1)[0]
    hour_start = day_start + timedelta(hours=hour)
    span_microseconds = max(1, int(spans[hour] * 1_000_000))
    offset_microseconds = rng.randrange(span_microseconds)
    return hour_start + timedelta(microseconds=offset_microseconds)


def sample_poisson(rng: random.Random, mean: float) -> int:
    """Draw an integer event count with the requested Poisson mean.

    Knuth's exact method is used for small streaming rates; a normal
    approximation avoids excessive loops for unusually large configured rates.
    """
    if mean < 0:
        raise ValueError("Poisson mean must be non-negative")
    if mean == 0:
        return 0
    if mean > 30:
        return max(0, round(rng.gauss(mean, mean ** 0.5)))

    threshold = math.exp(-mean)
    product = 1.0
    count = 0
    while product > threshold:
        count += 1
        product *= rng.random()
    return count - 1
