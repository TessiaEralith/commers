"""Structural tests for the Jupyter analytics notebook."""

from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK = ROOT / "jupyter" / "notebooks" / "01_ecommerce_analysis.ipynb"


class NotebookContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
        cls.code_cells = [
            "".join(cell.get("source", []))
            for cell in cls.notebook.get("cells", [])
            if cell.get("cell_type") == "code"
        ]
        cls.all_code = "\n\n".join(cls.code_cells)

    def test_notebook_is_nbformat_4(self) -> None:
        self.assertEqual(self.notebook.get("nbformat"), 4)
        self.assertGreaterEqual(len(self.notebook.get("cells", [])), 10)

    def test_every_code_cell_compiles(self) -> None:
        for index, source in enumerate(self.code_cells):
            with self.subTest(cell=index):
                ast.parse(source)

    def test_clickhouse_connection_uses_environment(self) -> None:
        self.assertIn("clickhouse_connect.get_client", self.all_code)
        self.assertIn('os.getenv("CH_HOST"', self.all_code)
        self.assertIn('os.getenv("CH_PASSWORD")', self.all_code)
        self.assertNotIn("change_me_clickhouse_password", self.all_code)

    def test_aggregate_queries_sum_preaggregated_metrics(self) -> None:
        self.assertIn("sum(orders_count)", self.all_code)
        self.assertIn("sum(revenue_rub)", self.all_code)
        self.assertIn("ecommerce.order_minute_agg", self.all_code)

    def test_category_aggregate_aliases_do_not_shadow_source_columns(self) -> None:
        category_cell = next(
            source for source in self.code_cells
            if "category_df = client.query_df" in source
        )
        self.assertIn("sum(returned_orders) AS total_returned_orders", category_cell)
        self.assertIn("sum(orders_count) AS total_orders", category_cell)
        self.assertIn("total_returned_orders / nullIf(total_orders, 0)", category_cell)
        self.assertNotIn("AS returned_orders", category_cell)
        self.assertNotIn("AS orders_count", category_cell)

    def test_contains_multiple_analytics_topics(self) -> None:
        for required in (
            "traffic_source",
            "delivery_type",
            "is_returned",
            "csat_score",
            "is_anomaly = 1",
            "quantileExact(0.99)",
        ):
            with self.subTest(required=required):
                self.assertIn(required, self.all_code)

    def test_contains_at_least_two_plot_types(self) -> None:
        self.assertGreaterEqual(self.all_code.count("plt.subplots"), 3)
        self.assertIn("ax.plot(", self.all_code)
        self.assertIn("ax.bar(", self.all_code)

    def test_contains_stream_freshness_check(self) -> None:
        self.assertIn("orders_last_5m", self.all_code)
        self.assertIn("seconds_since_latest_order", self.all_code)


if __name__ == "__main__":
    unittest.main()
