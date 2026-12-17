"""Unit tests for generator logic; no running ClickHouse is required."""

from __future__ import annotations

import random
import sys
import unittest
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "generator"))

from app.dynamics import (
    activity_multiplier, backfill_dates, daily_trend_factor,
    sample_poisson, sample_time_in_day, sample_time_until,
)
from app.factory import (
    CUSTOMER_COLUMNS,
    ORDER_COLUMNS,
    SESSION_COLUMNS,
    DataFactory,
)


class GeneratorFactoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
        self.factory = DataFactory(
            rng=random.Random(12345),
            customers=[],
            next_user_number=10001,
            next_order_number=500001,
            anomaly_probability=0.10,
        )
        customer_rows = self.factory.customer_rows(100, self.now)
        self.assertEqual(len(customer_rows), 100)

    def test_customer_rows_match_clickhouse_contract(self) -> None:
        customer = self.factory.customers[0]
        self.assertEqual(set(customer), set(CUSTOMER_COLUMNS))
        self.assertTrue(18 <= customer["age"] <= 75)
        self.assertIn(customer["gender"], ("M", "F", "Unknown"))
        self.assertIn(customer["city_tier"], ("Tier-1", "Tier-2", "Tier-3"))
        self.assertTrue(0 <= customer["loyalty_level"] <= 3)
        self.assertTrue(0 <= customer["tenure_days"] <= 1500)

    def test_session_order_relationships_and_ranges(self) -> None:
        timestamps = [self.now - timedelta(seconds=20 - i) for i in range(20)]
        session_rows, order_rows = self.factory.generate_bundle(
            timestamps, conversion_rate=0.25, reference_time=self.now
        )

        self.assertEqual(len(order_rows), 20)
        self.assertEqual(len(session_rows), 80)
        self.assertEqual(len(session_rows[0]), len(SESSION_COLUMNS))
        self.assertEqual(len(order_rows[0]), len(ORDER_COLUMNS))

        sessions_by_id = {row[0]: row for row in session_rows}
        self.assertEqual(len(sessions_by_id), len(session_rows))
        for order in order_rows:
            order_id, session_id, user_id, timestamp = order[:4]
            self.assertTrue(order_id.startswith("ORD_"))
            self.assertIn(session_id, sessions_by_id)
            self.assertEqual(sessions_by_id[session_id][1], user_id)
            self.assertLessEqual(sessions_by_id[session_id][2], timestamp)
            self.assertTrue(1 <= order[5] <= 25)  # items_count
            self.assertTrue(0.0 <= order[6] <= 50.0)  # discount_pct
            self.assertIsInstance(order[7], Decimal)
            self.assertTrue(150 <= float(order[7]) <= 150000)
            self.assertTrue(0 <= order[10] <= 21)  # delivery_days
            self.assertIn(order[12], (0, 1))
            self.assertIn(order[13], (0, 1))
            self.assertIn(order[14], (0, 1))

        for session in session_rows:
            self.assertIn(session[3], ("Organic", "Paid_Search", "Social", "Direct", "Email"))
            self.assertIn(session[4], ("Mobile_App", "Mobile_Web", "Desktop"))
            self.assertTrue(30 <= session[5] <= 3600)
            self.assertTrue(1 <= session[6] <= 50)
            self.assertIn(session[8], (0, 1))
            self.assertIn(session[9], (0, 1))

    def test_seed_reproducibility_for_generated_attributes(self) -> None:
        factory_a = DataFactory(random.Random(7), [], 10001, 500001, 0.0)
        factory_b = DataFactory(random.Random(7), [], 10001, 500001, 0.0)
        rows_a = factory_a.customer_rows(5, self.now)
        rows_b = factory_b.customer_rows(5, self.now)
        self.assertEqual(rows_a, rows_b)

    def test_daily_pattern_has_peak_and_night_valley(self) -> None:
        night = datetime(2026, 12, 17, 3, 0, tzinfo=timezone.utc)
        evening = datetime(2026, 12, 17, 20, 0, tzinfo=timezone.utc)
        self.assertLess(activity_multiplier(night), activity_multiplier(evening))

    def test_sampled_timestamps_are_timezone_aware(self) -> None:
        sampled = sample_time_in_day(random.Random(1), self.now.date())
        self.assertIsNotNone(sampled.tzinfo)
        self.assertEqual(sampled.utcoffset(), timedelta(0))

    def test_backfill_uses_completed_days_only(self) -> None:
        days = backfill_dates(self.now, 7)
        self.assertEqual(len(days), 7)
        self.assertEqual(days[-1], self.now.date() - timedelta(days=1))

    def test_backfill_nonconverting_sessions_use_the_same_day(self) -> None:
        day = self.now.date() - timedelta(days=1)
        sessions, orders = self.factory.generate_backfill_day(day, 10, 0.25, self.now)
        self.assertEqual(len(orders), 10)
        self.assertEqual(len(sessions), 40)
        for session in sessions:
            self.assertEqual(session[2].date(), day)

    def test_forced_anomalies_are_marked(self) -> None:
        factory = DataFactory(random.Random(99), self.factory.customers, 20000, 600000, 1.0)
        session_rows, order_rows = factory.generate_bundle(
            [self.now - timedelta(seconds=5)], 0.25, self.now
        )
        self.assertEqual(order_rows[0][14], 1)
        self.assertEqual(session_rows[0][9], 1)

    def test_historical_daily_volume_trend_increases(self) -> None:
        first = self.now.date() - timedelta(days=7)
        last = self.now.date() - timedelta(days=1)
        self.assertGreater(daily_trend_factor(last, first), daily_trend_factor(first, first))

    def test_session_ids_are_unique_across_same_seed_restarts(self) -> None:
        seed_factory = DataFactory(random.Random(101), [], 10001, 500001, 0.0)
        seed_factory.customer_rows(30, self.now)
        customers = list(seed_factory.customers)
        timestamps = [self.now - timedelta(seconds=60 - index) for index in range(12)]

        first_process = DataFactory(random.Random(42), list(reversed(customers)), 10031, 500001, 0.0)
        restarted_process = DataFactory(random.Random(42), customers, 10031, 500001, 0.0)
        self.assertEqual(
            [item["user_id"] for item in first_process.customers],
            [item["user_id"] for item in restarted_process.customers],
        )

        sessions_a, orders_a = first_process.generate_bundle(timestamps, 0.25, self.now)
        sessions_b, orders_b = restarted_process.generate_bundle(timestamps, 0.25, self.now)
        ids_a = {row[0] for row in sessions_a}
        ids_b = {row[0] for row in sessions_b}
        self.assertTrue(ids_a.isdisjoint(ids_b))

        sessions_by_id = {row[0]: row[1] for row in sessions_a + sessions_b}
        for order in orders_a + orders_b:
            self.assertEqual(sessions_by_id[order[1]], order[2])

        # Seeded business attributes/customer assignments remain reproducible;
        # only globally unique session keys differ across process restarts.
        normalized_a = [(row[0], row[2], row[3], row[4:]) for row in orders_a]
        normalized_b = [(row[0], row[2], row[3], row[4:]) for row in orders_b]
        self.assertEqual(normalized_a, normalized_b)

    def test_factory_sorts_loaded_customers(self) -> None:
        customers = [
            {"user_id": f"USR_{number:05d}", "loyalty_level": 0}
            for number in (10003, 10001, 10002)
        ]
        factory = DataFactory(random.Random(1), customers, 10004, 500001, 0.0)
        self.assertEqual(
            [row["user_id"] for row in factory.customers],
            ["USR_10001", "USR_10002", "USR_10003"],
        )

    def test_poisson_sampler_has_configured_mean(self) -> None:
        rng = random.Random(2026)
        values = [sample_poisson(rng, 0.23) for _ in range(20000)]
        observed_mean = sum(values) / len(values)
        self.assertAlmostEqual(observed_mean, 0.23, delta=0.015)

    def test_poisson_sampler_handles_zero_rate(self) -> None:
        self.assertEqual(sample_poisson(random.Random(1), 0.0), 0)

    def test_partial_day_backfill_never_creates_future_sessions_or_orders(self) -> None:
        day = self.now.date()
        end_time = self.now - timedelta(hours=2)
        sessions, orders = self.factory.generate_backfill_day(
            day, 20, 0.25, self.now, end_time=end_time
        )
        self.assertEqual(len(orders), 20)
        self.assertEqual(len(sessions), 80)
        self.assertTrue(all(row[3] < end_time for row in orders))
        self.assertTrue(all(row[2] < end_time for row in sessions if row[2].date() == day))

    def test_sample_time_until_respects_partial_day_boundary(self) -> None:
        end_time = self.now - timedelta(hours=3, minutes=17)
        samples = [sample_time_until(random.Random(index), self.now.date(), end_time)
                   for index in range(100)]
        self.assertTrue(all(sample < end_time for sample in samples))
        self.assertTrue(all(sample.date() == self.now.date() for sample in samples))


if __name__ == "__main__":
    unittest.main()
