"""Orchestrates bootstrap, historical backfill and live generation."""

from __future__ import annotations

import logging
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event

from .config import Settings
from .dynamics import (
    activity_multiplier, backfill_dates, daily_trend_factor, sample_poisson,
)
from .factory import CUSTOMER_COLUMNS, ORDER_COLUMNS, SESSION_COLUMNS, DataFactory
from .clickhouse_writer import ClickHouseWriter

logger = logging.getLogger(__name__)
HEARTBEAT_PATH = Path("/tmp/generator_heartbeat")


class GeneratorService:
    def __init__(self, settings: Settings, stop_event: Event) -> None:
        self.settings = settings
        self.stop_event = stop_event
        self.writer = ClickHouseWriter(settings, stop_event)
        self.rng = random.Random(settings.seed)
        self.factory: DataFactory | None = None

    def run(self) -> None:
        # A restarted container may retain its writable layer; remove an old
        # heartbeat so health reflects a successful batch from this process.
        HEARTBEAT_PATH.unlink(missing_ok=True)
        self.writer.wait_until_ready()
        now = datetime.now(timezone.utc)
        customers = self.writer.load_customers()
        max_user_number = self._max_suffix((row["user_id"] for row in customers), "USR_")
        max_order_number = self.writer.load_max_order_number()
        # Keep a reproducible seed on a fresh database, but move the random
        # stream forward when persisted order IDs show that this is a restart.
        self.rng = random.Random(self.settings.seed + max_order_number)
        self.factory = DataFactory(
            rng=self.rng,
            customers=customers,
            next_user_number=max(10001, max_user_number + 1),
            next_order_number=max(500001, max_order_number + 1),
            anomaly_probability=self.settings.anomaly_probability,
        )

        self._ensure_customer_population(now)
        if not self.writer.has_orders() and self.settings.startup_backfill_days > 0:
            self._run_backfill(now)
        elif self.settings.startup_backfill_days > 0:
            logger.info("Existing orders found; skipping one-time startup backfill")

        logger.info(
            "Generator started: customers=%d, target_orders_per_day=%.0f, "
            "interval=%.2fs, base_seed=%d, resumed_seed=%d",
            len(self.factory.customers), self.settings.target_orders_per_day,
            self.settings.interval_seconds, self.settings.seed,
            self.settings.seed + max_order_number,
        )
        while not self.stop_event.is_set():
            started = time.monotonic()
            self._run_live_batch(datetime.now(timezone.utc))
            HEARTBEAT_PATH.touch()
            elapsed = time.monotonic() - started
            self.stop_event.wait(max(0.0, self.settings.interval_seconds - elapsed))

    def _ensure_customer_population(self, now: datetime) -> None:
        assert self.factory is not None
        missing = max(0, self.settings.initial_customers - len(self.factory.customers))
        if missing == 0:
            logger.info("Loaded %d existing customers", len(self.factory.customers))
            return
        rows = self.factory.customer_rows(missing, now)
        self.writer.insert_rows(
            "customers", CUSTOMER_COLUMNS, rows, self.settings.batch_size
        )
        logger.info("Created %d initial customers", missing)

    def _run_backfill(self, now: datetime) -> None:
        assert self.factory is not None
        completed_days = backfill_dates(now, self.settings.startup_backfill_days)
        today = now.astimezone(timezone.utc).date()
        # In addition to N completed days, backfill the current day only up to
        # startup time. This removes the midnight-to-startup gap in the charts.
        days = completed_days + [today]
        if not days or self.settings.backfill_orders_per_day == 0:
            logger.info("Startup backfill disabled by configuration")
            return
        first_day = days[0]
        total_orders = 0
        logger.info(
            "Generating startup backfill: %d completed days plus current day, "
            "target %d orders/day",
            len(completed_days), self.settings.backfill_orders_per_day,
        )
        for day in days:
            day_start = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
            day_end = min(day_start + timedelta(days=1), now.astimezone(timezone.utc))
            day_fraction = max(0.0, (day_end - day_start).total_seconds() / 86400.0)
            if day_fraction <= 0:
                continue

            trend = daily_trend_factor(day, first_day)
            noise = self.rng.uniform(0.97, 1.03)
            count = max(0, round(
                self.settings.backfill_orders_per_day * day_fraction * trend * noise
            ))
            if count == 0:
                logger.info("Backfill skipped %s: startup is too early in the day", day.isoformat())
                continue

            sessions, orders = self.factory.generate_backfill_day(
                day, count, self.settings.conversion_rate, now, end_time=day_end
            )
            self.writer.insert_rows("sessions", SESSION_COLUMNS, sessions, self.settings.batch_size)
            self.writer.insert_rows("orders", ORDER_COLUMNS, orders, self.settings.batch_size)
            total_orders += len(orders)
            logger.info(
                "Backfilled %s through %s: %d orders, %d sessions",
                day.isoformat(), day_end.isoformat(), len(orders), len(sessions),
            )
        logger.info("Historical backfill completed: %d orders", total_orders)

    def _run_live_batch(self, now: datetime) -> None:
        assert self.factory is not None
        new_customers = self.factory.maybe_create_customers(
            now, self.settings.new_customer_probability
        )
        if new_customers:
            customer_rows = [
                [customer[column] for column in CUSTOMER_COLUMNS]
                for customer in new_customers
            ]
            self.writer.insert_rows("customers", CUSTOMER_COLUMNS, customer_rows, self.settings.batch_size)

        intensity = activity_multiplier(now)
        expected_orders = (
            self.settings.target_orders_per_day / 86400.0
            * self.settings.interval_seconds * intensity
        )
        order_count = sample_poisson(self.rng, expected_orders)
        if order_count == 0:
            logger.debug(
                "Live interval without orders: expected=%.4f, activity_multiplier=%.2f",
                expected_orders, intensity,
            )
            return
        order_times = sorted(
            now - timedelta(milliseconds=self.rng.randrange(0, 1500))
            for _ in range(order_count)
        )
        sessions, orders = self.factory.generate_bundle(
            order_times, self.settings.conversion_rate, now
        )
        # Sessions are inserted before orders so every order references an
        # already-persisted session. The MV is triggered by the orders insert.
        self.writer.insert_rows("sessions", SESSION_COLUMNS, sessions, self.settings.batch_size)
        self.writer.insert_rows("orders", ORDER_COLUMNS, orders, self.settings.batch_size)
        logger.info(
            "Live batch: %d sessions, %d orders, expected=%.3f orders/interval, "
            "activity_multiplier=%.2f",
            len(sessions), len(orders), expected_orders, intensity,
        )

    @staticmethod
    def _max_suffix(values, prefix: str) -> int:
        maximum = 0
        for value in values:
            if isinstance(value, str) and value.startswith(prefix):
                suffix = value[len(prefix):]
                if suffix.isdigit():
                    maximum = max(maximum, int(suffix))
        return maximum

    def close(self) -> None:
        self.writer.close()
