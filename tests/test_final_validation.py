"""Offline contract tests for the final stack validation utility."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "validate_stack", ROOT / "scripts" / "validate_stack.py"
)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class FinalValidationContractTests(unittest.TestCase):
    def test_all_six_runtime_containers_are_checked(self) -> None:
        self.assertEqual(
            set(module.CONTAINERS.values()),
            {
                "ecommerce-clickhouse",
                "ecommerce-superset-postgres",
                "ecommerce-superset-redis",
                "ecommerce-superset",
                "ecommerce-jupyter",
                "ecommerce-generator",
            },
        )

    def test_expected_clickhouse_tables_and_engines(self) -> None:
        self.assertEqual(
            set(module.REQUIRED_ENGINES),
            {"customers", "sessions", "orders", "order_minute_agg", "orders_to_minute_agg"},
        )
        self.assertIn("SummingMergeTree", module.REQUIRED_ENGINES["order_minute_agg"])
        self.assertIn("MaterializedView", module.REQUIRED_ENGINES["orders_to_minute_agg"])

    def test_mv_is_checked_by_summing_preaggregated_orders(self) -> None:
        self.assertIn("sum(orders_count)", module.METRICS_QUERY)
        self.assertNotIn("count() FROM ecommerce.order_minute_agg", module.METRICS_QUERY)

    def test_stream_freshness_is_checked(self) -> None:
        self.assertIn("orders_last_5m", module.METRICS_QUERY)
        self.assertIn("seconds_since_latest_order", module.METRICS_QUERY)

    def test_relationships_are_checked_by_both_keys(self) -> None:
        self.assertIn("o.user_id = c.user_id", module.LINKS_QUERY)
        self.assertIn("o.session_id = s.session_id AND o.user_id = s.user_id", module.LINKS_QUERY)
        self.assertIn("duplicate_session_ids", module.LINKS_QUERY)
        self.assertIn("HAVING count() > 1", module.LINKS_QUERY)

    def test_cli_has_snapshot_and_verify_commands(self) -> None:
        parser = module.build_parser()
        self.assertEqual(parser.parse_args(["snapshot"]).action, "snapshot")
        self.assertEqual(parser.parse_args(["verify"]).action, "verify")
        self.assertIsNone(parser.parse_args([]).action)


if __name__ == "__main__":
    unittest.main()
