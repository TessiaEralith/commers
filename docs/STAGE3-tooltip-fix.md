# Superset 5.0.0: fix tooltip spacing for the category donut

The concatenated hover text (`revenue_rub10,808,31461.47%`) is a known Apache Superset 5.0.0 regression. The ECharts tooltip helper creates an HTML table with three cells (metric label, formatted value, percentage), but the 5.0.0 XSS sanitizer strips inline `style` attributes from `table`, `tr` and `td`. The cell padding is therefore lost.

This patch applies a dashboard-level CSS workaround to `.echarts-tooltip table td`, so it restores visual spacing without weakening the XSS sanitizer. It also changes the pie chart metric to an ad-hoc SQL metric with the user-facing label `Выручка, ₽`, instead of the internal key `revenue_rub`.

## Apply

From the repository root:

```bash
unzip -o ~/Downloads/ecommerce-realtime-analytics-stage3-tooltip-fix.zip -d .
python -m unittest discover -s tests -v
sudo docker-compose config --quiet
sudo docker-compose up -d --force-recreate superset
sudo docker-compose logs -f superset
```

Wait until the provisioner finishes, then hard-refresh the dashboard with `Ctrl+Shift+R` and hover over a category slice. The tooltip should show the human label and readable separation between metric, value and percentage.

This is a CSS workaround for the pinned 5.0.0 image. It does not change chart data, ClickHouse tables, generator settings, or Docker volumes, and it does not disable/relax HTML sanitization.
