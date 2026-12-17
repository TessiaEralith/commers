# Fix: E-commerce revenue by category chart (Superset 5.0.0)

## Root cause

The chart uses the Superset 5.0 ECharts bar plugin (`echarts_timeseries_bar`).
For a categorical bar chart, Superset expects the category column in `x_axis`.
If it is placed in `groupby` while `x_axis` is absent, the chart is interpreted as
a time-series bar chart and raises:

`Datetime column not provided as part table configuration and is required by this type of chart`.

The Superset 5.0 migration from legacy `dist_bar` follows this exact conversion:
move the first `groupby` field to `x_axis` and clear `groupby`.

## Change

The provisioner now configures the chart with:

- `viz_type: echarts_timeseries_bar`
- `x_axis: main_category`
- `groupby: []`
- `granularity_sqla: order_timestamp` (used for the dashboard's time-range filtering)

This produces one bar per product category, while retaining the time-range filter.

## Apply

Extract this archive into the project root and overwrite the files.

```bash
unzip -o ~/Downloads/ecommerce-realtime-analytics-stage3-fix-category-bar.zip -d .
python -m unittest tests.test_superset_provision -v
sudo docker-compose config --quiet
sudo docker-compose up -d --force-recreate superset
sudo docker-compose logs -f superset
```

The Superset bootstrap script reruns the idempotent provisioner and updates the
existing chart with the same name. The PostgreSQL metadata volume and ClickHouse
data volumes are not removed.

After initialization, hard-refresh the dashboard (`Ctrl+Shift+R`). If the old
Explore tab remains open, close it and reopen the dashboard chart.
