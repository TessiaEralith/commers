"""Environment-based configuration for the data generator."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass


def _int(name: str, default: int, *, minimum: int = 0) -> int:
    raw = os.getenv(name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def _float(name: str, default: float, *, minimum: float | None = None) -> float:
    raw = os.getenv(name, str(default))
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, got {raw!r}")
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    ch_host: str
    ch_port: int
    ch_database: str
    ch_user: str
    ch_password: str
    seed: int
    batch_size: int
    interval_seconds: float
    target_orders_per_day: float
    anomaly_probability: float
    startup_backfill_days: int
    initial_customers: int
    backfill_orders_per_day: int
    conversion_rate: float
    new_customer_probability: float
    max_retries: int
    backoff_base_seconds: float
    backoff_max_seconds: float
    log_level: str

    @classmethod
    def from_env(cls) -> "Settings":
        ch_host = os.getenv("CH_HOST", "clickhouse").strip()
        ch_database = os.getenv("CH_DATABASE", "ecommerce").strip()
        ch_user = os.getenv("CH_USER", "ecommerce").strip()
        ch_password = os.getenv("CH_PASSWORD", "")
        if not ch_host or not ch_database or not ch_user:
            raise ValueError("CH_HOST, CH_DATABASE and CH_USER must not be empty")
        if not ch_password:
            raise ValueError("CH_PASSWORD must be set")

        anomaly_probability = _float("GENERATOR_ANOMALY_PROBABILITY", 0.015, minimum=0.0)
        if anomaly_probability > 1.0:
            raise ValueError("GENERATOR_ANOMALY_PROBABILITY must be <= 1")

        conversion_rate = _float("GENERATOR_CONVERSION_RATE", 0.25, minimum=0.01)
        if conversion_rate > 1.0:
            raise ValueError("GENERATOR_CONVERSION_RATE must be <= 1")

        new_customer_probability = _float(
            "GENERATOR_NEW_CUSTOMER_PROBABILITY", 0.005, minimum=0.0
        )
        if new_customer_probability > 1.0:
            raise ValueError("GENERATOR_NEW_CUSTOMER_PROBABILITY must be <= 1")

        interval = _float("GENERATOR_INTERVAL_SECONDS", 2.0, minimum=0.1)
        backoff_base = _float("GENERATOR_BACKOFF_BASE_SECONDS", 1.0, minimum=0.1)
        backoff_max = _float("GENERATOR_BACKOFF_MAX_SECONDS", 30.0, minimum=backoff_base)

        ch_port = _int("CH_PORT", 8123, minimum=1)
        if ch_port > 65535:
            raise ValueError(f"CH_PORT must be <= 65535, got {ch_port}")

        return cls(
            ch_host=ch_host,
            ch_port=ch_port,
            ch_database=ch_database,
            ch_user=ch_user,
            ch_password=ch_password,
            seed=_int("GENERATOR_SEED", 42, minimum=0),
            batch_size=_int("GENERATOR_BATCH_SIZE", 250, minimum=1),
            interval_seconds=interval,
            target_orders_per_day=_float(
                "GENERATOR_TARGET_ORDERS_PER_DAY", 10000.0, minimum=1.0
            ),
            anomaly_probability=anomaly_probability,
            startup_backfill_days=_int("GENERATOR_STARTUP_BACKFILL_DAYS", 7, minimum=0),
            initial_customers=_int("GENERATOR_INITIAL_CUSTOMERS", 1000, minimum=1),
            backfill_orders_per_day=_int(
                "GENERATOR_BACKFILL_ORDERS_PER_DAY", 10000, minimum=0
            ),
            conversion_rate=conversion_rate,
            new_customer_probability=new_customer_probability,
            max_retries=_int("GENERATOR_MAX_RETRIES", 5, minimum=1),
            backoff_base_seconds=backoff_base,
            backoff_max_seconds=backoff_max,
            log_level=os.getenv("GENERATOR_LOG_LEVEL", "INFO").upper(),
        )
