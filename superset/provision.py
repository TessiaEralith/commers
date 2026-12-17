#!/usr/bin/env python
"""Idempotently provision the ClickHouse connection, datasets and BI dashboard.

This script runs inside the Superset container after `superset db upgrade`,
admin creation and `superset init` have completed.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any
from urllib.parse import quote

LOG = logging.getLogger("superset.provision")
DATABASE_NAME = "ecommerce_clickhouse"
DASHBOARD_SLUG = "ecommerce-overview"
DASHBOARD_TITLE = "E-commerce | Обзор интернет-магазина"

# Superset 5.0.0 strips inline styles from table/tr/td inside ECharts tooltips.
# Re-add the spacing through dashboard CSS, outside the sanitized tooltip HTML.
DASHBOARD_TOOLTIP_CSS = """
/* Workaround for Apache Superset 5.0.0 tooltip spacing regression (#34198). */
.echarts-tooltip table {
  border-collapse: separate !important;
  border-spacing: 0 !important;
}
.echarts-tooltip table td {
  padding: 4px 8px !important;
  white-space: nowrap !important;
  vertical-align: middle !important;
}
.echarts-tooltip table td:first-child {
  padding-left: 0 !important;
  text-align: left !important;
  font-weight: 600 !important;
}
.echarts-tooltip table td:nth-child(2),
.echarts-tooltip table td:nth-child(3) {
  text-align: right !important;
}
.echarts-tooltip table td + td {
  padding-left: 14px !important;
}
"""


def _required_env(name: str, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if value is None or value == "":
        raise RuntimeError(f"Required environment variable {name} is not set")
    return value


def build_clickhouse_uri(
    username: str, host: str, port: int, database: str
) -> str:
    """Return a password-free SQLAlchemy URI; password is stored encrypted by FAB."""
    safe_user = quote(username, safe="")
    safe_database = quote(database, safe="")
    return f"clickhousedb://{safe_user}@{host}:{port}/{safe_database}"


def build_native_filters(orders_dataset_id: int, aggregate_dataset_id: int) -> list[dict[str, Any]]:
    """Keep the category filter interactive; chart-relative time ranges stay live.

    A dashboard-wide time filter is intentionally omitted. Its selected range is
    preserved as dashboard filter state during timed refresh, which can leave the
    effective upper bound at the time the dashboard was opened. Each chart instead
    owns a relative `time_range` (for example, `Last 7 days`) that is resolved when
    the chart query is executed. The category filter satisfies the assignment's
    interactive-filter requirement without pinning the live time boundary.
    """
    scope = {"rootPath": ["ROOT_ID"], "excluded": []}
    return [
        {
            "id": "NATIVE_FILTER-CATEGORY",
            "name": "Категория товаров",
            "filterType": "filter_select",
            "targets": [
                {"datasetId": orders_dataset_id, "column": {"name": "main_category"}},
                {"datasetId": aggregate_dataset_id, "column": {"name": "main_category"}},
            ],
            "defaultDataMask": {
                "extraFormData": {"filters": []},
                "filterState": {"value": []},
            },
            "controlValues": {
                "defaultToFirstItem": False,
                "enableEmptyFilter": True,
                "inverseSelection": False,
                "multiSelect": True,
                "searchAllOptions": False,
                "sortAscending": True,
            },
            "cascadeParentIds": [],
            "scope": scope,
            "type": "NATIVE_FILTER",
        },
    ]


def build_dashboard_layout(charts: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a balanced dashboard: wide trend/KPI, then pie/top customers."""
    if len(charts) != 4:
        raise ValueError(f"Expected exactly 4 charts, received {len(charts)}")

    layout: dict[str, Any] = {
        "ROOT_ID": {"id": "ROOT_ID", "type": "ROOT", "children": ["GRID_ID"]},
        "GRID_ID": {
            "id": "GRID_ID",
            "type": "GRID",
            "children": ["ROW-1", "ROW-2"],
            "parents": ["ROOT_ID"],
        },
        "DASHBOARD_VERSION_KEY": "v3",
    }

    # Row 1: wide trend (9/12) + compact KPI (3/12).
    # Row 2: compact category donut (4/12) + wide top-10 table (8/12).
    rows = [
        {"id": "ROW-1", "items": [(0, 9, 44), (3, 3, 44)]},
        {"id": "ROW-2", "items": [(1, 4, 50), (2, 8, 50)]},
    ]

    for row in rows:
        row_id = row["id"]
        column_ids: list[str] = []
        for column_index, (chart_index, width, height) in enumerate(row["items"], start=1):
            chart_info = charts[chart_index]
            chart_id = int(chart_info["id"])
            chart_key = f"CHART-{chart_id}"
            column_key = f"COLUMN-{row_id}-{column_index}"
            column_ids.append(column_key)
            layout[chart_key] = {
                "id": chart_key,
                "type": "CHART",
                "children": [],
                "parents": ["ROOT_ID", "GRID_ID", row_id, column_key],
                "meta": {
                    "chartId": chart_id,
                    "sliceName": chart_info["name"],
                    "uuid": chart_info.get("uuid") or f"chart-{chart_id}",
                    "width": width,
                    "height": height,
                },
            }
            layout[column_key] = {
                "id": column_key,
                "type": "COLUMN",
                "children": [chart_key],
                "parents": ["ROOT_ID", "GRID_ID", row_id],
                "meta": {"background": "BACKGROUND_WHITE", "width": width},
            }
        layout[row_id] = {
            "id": row_id,
            "type": "ROW",
            "children": column_ids,
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_WHITE"},
        }

    return layout


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _metric_definitions(dataset_name: str) -> list[dict[str, str]]:
    if dataset_name == "orders":
        return [
            {"name": "revenue_rub", "expression": "SUM(order_amount_rub)", "type": "sum", "format": ",.0f"},
            {"name": "revenue_bn", "expression": "SUM(order_amount_rub) / 1000000000", "type": "sum", "format": ",.2f"},
            {"name": "orders_count", "expression": "COUNT(*)", "type": "count", "format": "SMART_NUMBER"},
            {"name": "returned_orders", "expression": "SUM(is_returned)", "type": "sum", "format": "SMART_NUMBER"},
            {"name": "anomaly_orders", "expression": "SUM(is_anomaly)", "type": "sum", "format": "SMART_NUMBER"},
        ]
    if dataset_name == "order_minute_agg":
        return [
            {"name": "orders_total", "expression": "SUM(orders_count)", "type": "sum", "format": "SMART_NUMBER"},
            {"name": "revenue_total", "expression": "SUM(revenue_rub)", "type": "sum", "format": ",.0f"},
            {"name": "returns_total", "expression": "SUM(returned_orders)", "type": "sum", "format": "SMART_NUMBER"},
            {"name": "anomalies_total", "expression": "SUM(anomaly_orders)", "type": "sum", "format": "SMART_NUMBER"},
        ]
    raise ValueError(f"Unsupported metric dataset: {dataset_name}")


def _ensure_metrics(dataset: Any, SqlMetric: Any) -> None:
    existing = {metric.metric_name: metric for metric in dataset.metrics}
    for spec in _metric_definitions(dataset.table_name):
        metric = existing.get(spec["name"])
        if metric is None:
            metric = SqlMetric(metric_name=spec["name"])
            dataset.metrics.append(metric)
        metric.expression = spec["expression"]
        metric.metric_type = spec["type"]
        metric.verbose_name = spec["name"].replace("_", " ").title()
        metric.d3format = spec["format"]
        metric.description = f"Автоматически созданная метрика: {spec['expression']}"


def _ensure_dataset(db: Any, SqlaTable: Any, SqlMetric: Any, database: Any, admin: Any,
                    table_name: str, datetime_column: str, description: str) -> Any:
    dataset = (
        db.session.query(SqlaTable)
        .filter(SqlaTable.database_id == database.id)
        .filter(SqlaTable.table_name == table_name)
        .filter(SqlaTable.schema.is_(None))
        .filter(SqlaTable.sql.is_(None))
        .one_or_none()
    )
    if dataset is None:
        dataset = SqlaTable(table_name=table_name, schema=None, database=database)
        db.session.add(dataset)
        db.session.flush()

    dataset.main_dttm_col = datetime_column
    dataset.description = description
    dataset.cache_timeout = -1  # -1 disables chart-data caching for live data
    dataset.owners = [admin]
    dataset.fetch_metadata()
    _ensure_metrics(dataset, SqlMetric)
    db.session.add(dataset)
    db.session.commit()

    if datetime_column not in dataset.column_names:
        raise RuntimeError(
            f"Expected temporal column {datetime_column!r} in dataset {table_name!r}; "
            f"found: {dataset.column_names}"
        )
    return dataset


def _metric_name(name: str) -> str:
    return name


def _chart_specs(orders: Any, aggregate: Any) -> list[dict[str, Any]]:
    orders_metric = _metric_name("revenue_rub")
    # Use an explicit ad-hoc SQL metric in the chart itself. This avoids relying
    # on a stale saved SqlMetric reference in Superset metadata and guarantees
    # that the chart sums order counts from the SummingMergeTree aggregate table.
    count_metric = {
        "expressionType": "SQL",
        "sqlExpression": "SUM(orders_count)",
        "label": "Количество заказов",
        "hasCustomLabel": True,
    }
    return [
        {
            "name": "Динамика заказов (15 минут)",
            "previous_names": ["Количество заказов по минутам"],
            "dataset": aggregate,
            "viz_type": "echarts_timeseries_line",
            "description": "Количество заказов за каждые 15 минут. Одна ломаная линия без сглаживания и заливки; источник — Materialized View ClickHouse.",
            "params": {
                "granularity_sqla": "order_minute",
                "time_grain_sqla": "PT15M",
                "time_range": "Last 7 days",
                "metrics": [count_metric],
                "groupby": [],
                "row_limit": 10000,
                "seriesType": "line",
                "area": False,
                "markerEnabled": False,
                "show_legend": False,
                "rich_tooltip": True,
                "show_brush": False,
                "tooltipTimeFormat": "smart_date",
                "x_axis_time_format": "%d %b %H:%M",
                "y_axis_format": ",.0f",
                "color_scheme": "supersetColors",
                "adhoc_filters": [],
                "extra_form_data": {},
            },
        },
        {
            "name": "Выручка по категориям",
            "dataset": orders,
            # Pie is a categorical chart and does not require a time-series
            # granularity. The dashboard time filter still applies to orders.
            "viz_type": "pie",
            "description": "Доли категорий товаров в суммарной выручке за выбранный период.",
            "params": {
                # Pie is non-timeseries, but granularity_sqla is retained as
                # the dataset's time-filter column so dashboard time filters
                # still constrain orders by order_timestamp.
                "granularity_sqla": "order_timestamp",
                "time_range": "Last 7 days",
                "metric": {
                    "expressionType": "SQL",
                    "sqlExpression": "SUM(order_amount_rub)",
                    "label": "Выручка, ₽",
                    "hasCustomLabel": True,
                },
                "groupby": ["main_category"],
                "row_limit": 10,
                "sort_by_metric": True,
                "donut": True,
                "innerRadius": 52,
                "outerRadius": 72,
                # No text is drawn over slices; category names live in the legend.
                "show_labels": False,
                "show_legend": True,
                "legendType": "plain",
                "legendOrientation": "right",
                "legendMargin": 8,
                "show_total": False,
                "number_format": ",.0f",
                "color_scheme": "supersetColors",
                "adhoc_filters": [],
                "extra_form_data": {},
            },
        },
        {
            "name": "Топ-10 покупателей по выручке",
            "dataset": orders,
            "viz_type": "table",
            "description": "Десять клиентов с наибольшей суммой заказов за выбранный период.",
            "params": {
                "query_mode": "aggregate",
                "time_range": "Last 7 days",
                "granularity_sqla": "order_timestamp",
                "groupby": ["user_id"],
                "metrics": [orders_metric, "orders_count"],
                "all_columns": [],
                "percent_metrics": [],
                "order_by_cols": [_json([orders_metric, False])],
                "order_desc": True,
                "row_limit": 10,
                "page_length": 10,
                "server_pagination": False,
                "show_cell_bars": False,
                "align_pn": False,
                "color_pn": False,
                "include_search": False,
                "column_config": {
                    "user_id": {
                        "columnWidth": 150,
                        "horizontalAlign": "left",
                        "truncateLongCells": True,
                    },
                    "Revenue Rub": {
                        "columnWidth": 220,
                        "horizontalAlign": "right",
                        "d3NumberFormat": ",.0f",
                        "showCellBars": False,
                    },
                    "Orders Count": {
                        "columnWidth": 130,
                        "horizontalAlign": "right",
                        "d3NumberFormat": ",.0f",
                        "showCellBars": False,
                    },
                },
                "table_timestamp_format": "smart_date",
                "adhoc_filters": [],
                "extra_form_data": {},
            },
        },
        {
            "name": "Выручка за период",
            "dataset": orders,
            "viz_type": "big_number_total",
            "description": "Суммарная выручка за интервал, выбранный фильтром времени.",
            "params": {
                "time_range": "Last 7 days",
                "metric": "revenue_bn",
                "subheader": "млрд ₽ за выбранный период",
                "header_font_size": 0.3,
                "subheader_font_size": 0.125,
                "y_axis_format": ",.2f",
                "adhoc_filters": [],
                "extra_form_data": {},
            },
        },
    ]


def _ensure_chart(db: Any, Slice: Any, admin: Any, spec: dict[str, Any]) -> Any:
    chart_query = db.session.query(Slice)
    chart = chart_query.filter_by(slice_name=spec["name"]).one_or_none()
    if chart is None and spec.get("previous_names"):
        chart = chart_query.filter(Slice.slice_name.in_(spec["previous_names"])).one_or_none()
    if chart is None:
        chart = Slice(slice_name=spec["name"])

    chart.slice_name = spec["name"]
    dataset = spec["dataset"]
    chart.datasource_id = dataset.id
    chart.datasource_type = "table"
    chart.datasource_name = dataset.datasource_name
    chart.viz_type = spec["viz_type"]
    chart.description = spec["description"]
    chart.cache_timeout = -1  # -1 disables chart-data caching for live data
    chart.owners = [admin]
    db.session.add(chart)
    db.session.flush()

    params = dict(spec["params"])
    params.update({
        "datasource": f"{dataset.id}__table",
        "viz_type": spec["viz_type"],
        "slice_id": chart.id,
    })
    chart.params = _json(params)
    chart.query_context = None
    db.session.add(chart)
    db.session.flush()
    return chart


def _create_or_update_dashboard(db: Any, Dashboard: Any, admin: Any,
                                charts: list[Any], filters: list[dict[str, Any]]) -> Any:
    dashboard = db.session.query(Dashboard).filter_by(slug=DASHBOARD_SLUG).one_or_none()
    if dashboard is None:
        dashboard = Dashboard(dashboard_title=DASHBOARD_TITLE, slug=DASHBOARD_SLUG)

    layout = build_dashboard_layout([
        {
            "id": chart.id,
            "name": chart.slice_name,
            "uuid": str(getattr(chart, "uuid", "") or f"chart-{chart.id}"),
        }
        for chart in charts
    ])
    metadata = {
        "show_native_filters": "NATIVE_FILTER",
        "native_filter_configuration": filters,
        "refresh_frequency": 30,
        "timed_refresh_immune_slices": [],
        "expanded_slices": {},
        "filter_scopes": {},
        "default_filters": "{}",
        "color_scheme": "supersetColors",
        "show_chart_timestamps": True,
    }

    dashboard.dashboard_title = DASHBOARD_TITLE
    dashboard.css = DASHBOARD_TOOLTIP_CSS
    dashboard.description = (
        "Мониторинг выручки, заказов, категорий и покупателей. "
        "Линейный график построен на Materialized View ClickHouse; KPI выручки показан в миллиардах рублей. "
        "Дашборд обновляется каждые 30 секунд."
    )
    dashboard.position_json = _json(layout)
    dashboard.json_metadata = _json(metadata)
    dashboard.slices = charts
    dashboard.owners = [admin]
    dashboard.published = True
    db.session.add(dashboard)
    db.session.commit()
    return dashboard


def provision() -> None:
    """Create/update the database connection, datasets, charts and dashboard."""
    from superset.app import create_app

    app = create_app()
    with app.app_context():
        from sqlalchemy import text
        from superset import db, security_manager
        from superset.connectors.sqla.models import SqlaTable, SqlMetric
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.models.slice import Slice

        ch_host = _required_env("CH_HOST", "clickhouse")
        ch_port = int(_required_env("CH_PORT", "8123"))
        ch_database = _required_env("CH_DATABASE", "ecommerce")
        ch_user = _required_env("CH_USER", "ecommerce")
        ch_password = _required_env("CH_PASSWORD")
        admin_username = _required_env("SUPERSET_ADMIN_USERNAME", "admin")

        admin = (
            db.session.query(security_manager.user_model)
            .filter_by(username=admin_username)
            .one_or_none()
        )
        if admin is None:
            raise RuntimeError(f"Superset admin user {admin_username!r} was not found")

        uri = build_clickhouse_uri(ch_user, ch_host, ch_port, ch_database)
        database = db.session.query(Database).filter_by(database_name=DATABASE_NAME).one_or_none()
        if database is None:
            database = Database(database_name=DATABASE_NAME)
        database.verbose_name = "E-commerce ClickHouse"
        database.sqlalchemy_uri = uri
        database.password = ch_password
        database.expose_in_sqllab = True
        database.allow_run_async = False
        database.allow_ctas = False
        database.allow_cvas = False
        database.allow_dml = False
        # Explicitly bypass database-level chart-result cache as well.
        database.cache_timeout = -1
        database.extra = _json({
            "metadata_params": {},
            "engine_params": {},
            "metadata_cache_timeout": {},
            "schemas_allowed_for_file_upload": [],
        })
        db.session.add(database)
        db.session.commit()

        LOG.info("Testing Superset -> ClickHouse connection")
        with database.get_sqla_engine() as engine:
            with engine.connect() as connection:
                result = connection.execute(text("SELECT 1")).scalar()
                if result != 1:
                    raise RuntimeError("ClickHouse connection test returned unexpected result")

        orders = _ensure_dataset(
            db, SqlaTable, SqlMetric, database, admin,
            "orders", "order_timestamp",
            "Заказы интернет-магазина: выручка, категория, способы оплаты, доставка и возвраты.",
        )
        aggregate = _ensure_dataset(
            db, SqlaTable, SqlMetric, database, admin,
            "order_minute_agg", "order_minute",
            "Минутные агрегаты заказов из ClickHouse Materialized View.",
        )

        charts = [_ensure_chart(db, Slice, admin, spec) for spec in _chart_specs(orders, aggregate)]
        filters = build_native_filters(orders.id, aggregate.id)
        dashboard = _create_or_update_dashboard(db, Dashboard, admin, charts, filters)

        LOG.info("ClickHouse database connection ready: %s", uri.replace(ch_user, "***", 1))
        LOG.info("Datasets ready: orders=%s, order_minute_agg=%s", orders.id, aggregate.id)
        LOG.info("Created/updated %d charts", len(charts))
        LOG.info("Dashboard ready: /superset/dashboard/%s/", dashboard.slug)
        LOG.info("Provisioning completed")


def main() -> int:
    logging.basicConfig(
        level=os.getenv("SUPERSET_PROVISION_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    provision()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
