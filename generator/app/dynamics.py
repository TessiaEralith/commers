"""Time-dependent activity model used by both backfill and live generation."""

from __future__ import annotations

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
