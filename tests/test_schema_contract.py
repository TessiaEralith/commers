"""Lightweight contract tests for the initial ClickHouse schema."""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "clickhouse" / "init" / "01_schema.sql").read_text(encoding="utf-8")


class SchemaContractTests(unittest.TestCase):
    def test_core_tables_exist(self):
        for table in ("customers", "sessions", "orders", "order_minute_agg"):
            with self.subTest(table=table):
                self.assertIn(f"ecommerce.{table}", SQL)

    def test_materialized_view_exists(self):
        self.assertIn("CREATE MATERIALIZED VIEW IF NOT EXISTS ecommerce.orders_to_minute_agg", SQL)
        self.assertIn("TO ecommerce.order_minute_agg", SQL)

    def test_relationship_keys_exist(self):
        self.assertIn("user_id String", SQL)
        self.assertIn("session_id UUID", SQL)

    def test_order_fields_cover_assignment(self):
        for column in (
            "order_timestamp", "main_category", "items_count", "discount_pct",
            "order_amount_rub", "payment_method", "delivery_type", "delivery_days",
            "csat_score", "is_returned", "churn_90d",
        ):
            with self.subTest(column=column):
                self.assertIn(column, SQL)


if __name__ == "__main__":
    unittest.main()
