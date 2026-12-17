"""Dependency-free tests for Superset dashboard provisioning structures."""

import importlib.util
import pathlib
import unittest

MODULE_PATH = pathlib.Path(__file__).parents[1] / "superset" / "provision.py"
SPEC = importlib.util.spec_from_file_location("superset_provision", MODULE_PATH)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class ProvisioningStructureTests(unittest.TestCase):
    def test_uri_does_not_embed_password(self):
        uri = module.build_clickhouse_uri("shop user", "clickhouse", 8123, "ecommerce")
        self.assertEqual(uri, "clickhousedb://shop%20user@clickhouse:8123/ecommerce")
        self.assertNotIn("password", uri)

    def test_native_filters_keep_category_filter_without_stale_global_time_filter(self):
        filters = module.build_native_filters(11, 12)
        self.assertEqual(len(filters), 1)
        self.assertEqual(filters[0]["filterType"], "filter_select")
        self.assertEqual(
            [item["datasetId"] for item in filters[0]["targets"]], [11, 12]
        )
        self.assertTrue(filters[0]["controlValues"]["multiSelect"])
        self.assertNotIn("filter_time", {item["filterType"] for item in filters})

    def test_dashboard_layout_contains_four_charts(self):
        charts = [
            {"id": i, "name": f"Chart {i}", "uuid": f"uuid-{i}"}
            for i in range(1, 5)
        ]
        layout = module.build_dashboard_layout(charts)
        chart_components = [v for k, v in layout.items() if k.startswith("CHART-")]
        self.assertEqual(len(chart_components), 4)
        self.assertEqual(layout["ROOT_ID"]["children"], ["GRID_ID"])
        self.assertEqual(layout["GRID_ID"]["children"], ["ROW-1", "ROW-2"])
        row1_columns = layout["ROW-1"]["children"]
        row2_columns = layout["ROW-2"]["children"]
        self.assertEqual([layout[c]["meta"]["width"] for c in row1_columns], [9, 3])
        self.assertEqual([layout[c]["meta"]["width"] for c in row2_columns], [4, 8])
        self.assertTrue(all(layout[c]["meta"]["background"] == "BACKGROUND_WHITE" for c in row1_columns + row2_columns))

    def test_dashboard_layout_rejects_wrong_chart_count(self):
        with self.assertRaises(ValueError):
            module.build_dashboard_layout([])

    def test_metric_definitions_cover_orders_and_materialized_view(self):
        order_metrics = module._metric_definitions("orders")
        agg_metrics = module._metric_definitions("order_minute_agg")
        self.assertIn("revenue_rub", {m["name"] for m in order_metrics})
        revenue_bn = next(m for m in order_metrics if m["name"] == "revenue_bn")
        self.assertIn("1000000000", revenue_bn["expression"])
        self.assertEqual(revenue_bn["format"], ",.2f")
        self.assertIn("orders_total", {m["name"] for m in agg_metrics})
        self.assertEqual(
            next(m for m in agg_metrics if m["name"] == "orders_total")["expression"],
            "SUM(orders_count)",
        )

    def test_chart_types_are_registered_in_superset_5(self):
        from types import SimpleNamespace

        charts = module._chart_specs(SimpleNamespace(), SimpleNamespace())
        self.assertEqual(charts[0]["viz_type"], "echarts_timeseries_line")
        self.assertEqual(charts[1]["viz_type"], "pie")
        self.assertEqual(charts[0]["params"]["groupby"], [])
        self.assertEqual(charts[0]["params"]["time_grain_sqla"], "PT15M")
        self.assertEqual(charts[0]["params"]["seriesType"], "line")
        self.assertFalse(charts[0]["params"]["area"])
        self.assertFalse(charts[0]["params"]["markerEnabled"])
        self.assertEqual(charts[1]["params"]["groupby"], ["main_category"])
        pie_metric = charts[1]["params"]["metric"]
        self.assertEqual(pie_metric["expressionType"], "SQL")
        self.assertEqual(pie_metric["sqlExpression"], "SUM(order_amount_rub)")
        self.assertEqual(pie_metric["label"], "Выручка, ₽")
        self.assertTrue(pie_metric["hasCustomLabel"])
        self.assertFalse(charts[1]["params"]["show_labels"])
        self.assertTrue(charts[1]["params"]["show_legend"])
        self.assertEqual(charts[1]["params"]["legendOrientation"], "right")
        # A non-timeseries chart can still set granularity_sqla as the
        # temporal filter column; the pie query does not require a time axis.
        self.assertEqual(charts[1]["params"]["granularity_sqla"], "order_timestamp")
        self.assertNotIn("time_grain_sqla", charts[1]["params"])

    def test_live_dataset_charts_disable_data_cache(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn("dataset.cache_timeout = -1", source)
        self.assertIn("chart.cache_timeout = -1", source)
        self.assertIn("database.cache_timeout = -1", source)

    def test_kpi_is_scaled_to_billions_and_uses_small_font(self):
        from types import SimpleNamespace

        _, _, _, kpi = module._chart_specs(SimpleNamespace(), SimpleNamespace())
        self.assertEqual(kpi["params"]["metric"], "revenue_bn")
        self.assertEqual(kpi["params"]["header_font_size"], 0.3)
        self.assertEqual(kpi["params"]["subheader_font_size"], 0.125)
        self.assertIn("млрд ₽", kpi["params"]["subheader"])

    def test_top_customers_table_is_strictly_limited_and_minimal(self):
        from types import SimpleNamespace

        _, _, top, _ = module._chart_specs(SimpleNamespace(), SimpleNamespace())
        params = top["params"]
        self.assertEqual(params["row_limit"], 10)
        self.assertEqual(params["page_length"], 10)
        self.assertFalse(params["show_cell_bars"])
        self.assertFalse(params["include_search"])
        self.assertFalse(params["column_config"]["Revenue Rub"]["showCellBars"])
        self.assertEqual(params["column_config"]["Revenue Rub"]["d3NumberFormat"], ",.0f")

    def test_category_chart_is_not_a_timeseries_visualization(self):
        from types import SimpleNamespace

        _, category_chart, _, _ = module._chart_specs(SimpleNamespace(), SimpleNamespace())
        self.assertEqual(category_chart["viz_type"], "pie")
        self.assertEqual(category_chart["params"]["granularity_sqla"], "order_timestamp")
        self.assertNotIn("time_grain_sqla", category_chart["params"])

    def test_dashboard_refresh_is_enabled_and_timestamps_are_visible(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn('"refresh_frequency": 30', source)
        self.assertIn('"show_chart_timestamps": True', source)

    def test_trend_uses_relative_time_range(self):
        from types import SimpleNamespace

        charts = module._chart_specs(SimpleNamespace(), SimpleNamespace())
        self.assertEqual(charts[0]["params"]["time_range"], "Last 7 days")
        self.assertEqual(charts[1]["params"]["time_range"], "Last 7 days")
        self.assertEqual(charts[2]["params"]["time_range"], "Last 7 days")
        self.assertEqual(charts[3]["params"]["time_range"], "Last 7 days")

    def test_dashboard_tooltip_css_restores_spacing_after_html_sanitization(self):
        css = module.DASHBOARD_TOOLTIP_CSS
        self.assertIn(".echarts-tooltip table td", css)
        self.assertIn("padding: 4px 8px", css)
        self.assertIn("padding-left: 14px", css)
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn("dashboard.css = DASHBOARD_TOOLTIP_CSS", source)



if __name__ == "__main__":
    unittest.main()
