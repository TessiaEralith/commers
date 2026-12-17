# Superset dashboard visual polish

This patch refines the four existing charts without changing the ClickHouse schema, generated data, Docker Compose services, or Superset database volumes.

## Changes

1. **Orders over time** — keeps `echarts_timeseries_line`, but uses a regular angular line (`seriesType: line`), with no area fill and no point markers. The chart stays on 15-minute buckets from `order_minute_agg`.
2. **Revenue KPI** — adds `revenue_bn = SUM(order_amount_rub) / 1e9` and displays the result in billions of rubles. Uses Superset 5.0 Big Number font controls (`header_font_size=0.3`, `subheader_font_size=0.125`) to keep the value inside a compact card.
3. **Revenue by category** — keeps the donut chart but disables slice labels. Category names are shown in a plain legend on the right, so text cannot overlap the slices.
4. **Top-10 customers** — explicitly limits the result to 10 rows, uses a 10-row page, disables table cell bars/search, and sets readable column widths and numeric formatting.
5. **Dashboard layout** — row 1 is a wide line chart (9/12) plus compact KPI (3/12); row 2 is a donut (4/12) plus a wide table (8/12).

## Apply

From the project root:

```bash
unzip -o ~/Downloads/ecommerce-realtime-analytics-stage3-visual-polish.zip -d .
python -m unittest discover -s tests -v
sudo docker-compose config --quiet
sudo docker-compose up -d --force-recreate superset
sudo docker-compose logs -f superset
```

Wait for the bootstrap script to report that provisioning completed, then hard-refresh the dashboard (`Ctrl+Shift+R`).

The provisioner updates existing charts by their stable names, adds the `revenue_bn` metric to the existing `orders` dataset, and updates the dashboard layout. It does not delete database volumes or data.

## Expected appearance

- one angular line, not a smoothed curve and not an area chart;
- KPI value similar to `1.45` with a `млрд ₽ за выбранный период` subtitle;
- donut without text inside slices, with category legend at the right;
- exactly 10 table rows, no grey in-cell bars, thousands separators in monetary values.

## Note

Unit tests validate the provisioner configuration. They do not execute the Superset container or render screenshots. Verify the actual result in the running Superset instance after provisioning.
