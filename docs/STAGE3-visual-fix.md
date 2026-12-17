# Stage 3 visual cleanup

## Why the category chart failed

The previous chart used `echarts_timeseries_bar`. It is still a time-series visualization and its query requires a temporal granularity. Setting `x_axis=main_category` did not turn the backend query into a non-time-series query, so the Superset backend continued to raise the missing-datetime-column validation error.

The category revenue chart now uses the native `pie` visualization with `groupby=["main_category"]` and `metric="revenue_rub"`. The chart is non-timeseries (so it does not need a time axis), but keeps `granularity_sqla="order_timestamp"` as the temporal filter column. This allows dashboard time-range filters to constrain the data without requiring a time-series visualization.

## Visual changes

- The trend still reads the ClickHouse minute Materialized View, but groups it into 15-minute buckets and uses a smooth, lightly filled line to reduce the spiky appearance.
- Layout is balanced: trend 8/12 + KPI 4/12; category donut 4/12 + top-customer table 8/12.
- Dashboard row/column backgrounds are set to white rather than transparent.
- Revenue values use thousands separators and no unnecessary decimal digits.
- Top-customer table cell bars are disabled for a cleaner table.

## Apply

```bash
unzip -o ~/Downloads/ecommerce-realtime-analytics-stage3-visual-fix.zip -d .
python -m unittest discover -s tests -v
sudo docker-compose config --quiet
sudo docker-compose up -d --force-recreate superset
sudo docker-compose logs -f superset
```

After provisioning, hard-refresh the dashboard with `Ctrl+Shift+R`.

## Wallpaper showing through the page (Hyprland)

If the desktop wallpaper is visible through the entire Firefox window, that is compositor/window opacity, not a Superset chart setting. Check:

```bash
hyprctl activewindow
hyprctl getoption decoration:active_opacity
hyprctl getoption decoration:inactive_opacity
```

For a temporary test, set the active opacity to 1:

```bash
hyprctl keyword decoration:active_opacity 1.0
```

If Firefox still has a per-window opacity rule, make its opacity 1 and mark it opaque. On Hyprland 0.56 Lua configuration, for example:

```lua
hl.window_rule({
  match = { class = "firefox" },
  opacity = "1.0 override 1.0 override",
  opaque = true,
})
```

Use the actual class reported by `hyprctl activewindow` if it differs from `firefox`.
