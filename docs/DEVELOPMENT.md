# Development workflow

## Milestones and commits

Create a separate commit after each milestone has passed its local checks.

1. `chore: scaffold e-commerce analytics infrastructure` — Compose, persistent volumes, ClickHouse schema, Superset/Jupyter images.
2. `feat(generator): add realistic e-commerce event streams` — customers, sessions and orders; seasonality, trend, anomalies, batch insert, retry and shutdown.
3. `feat(superset): provision ClickHouse datasets and dashboard` — database connection, datasets, charts, dashboard and native filters.
4. `feat(jupyter): add e-commerce analysis notebook` — at least three queries, two plots, anomaly analysis and written findings.
5. `test: add pipeline checks and complete documentation` — end-to-end checks, screenshots and final README.

## Local checks

```bash
python scripts/check_stage1.py
python -m unittest discover -s tests -v
docker compose config
docker compose up -d --build
docker compose ps
```

## Data model conventions

- Store event timestamps in UTC.
- `user_id` is a stable string identifier (`USR_...`).
- `session_id` is a UUID.
- `order_id` is a stable string identifier (`ORD_...`).
- Every session must refer to an existing customer.
- Every order must refer to an existing customer and a session belonging to that customer.
- `is_anomaly` identifies intentionally generated outliers.

## ClickHouse materialized aggregate

The materialized view processes newly inserted blocks in `orders`. The target is a
`SummingMergeTree`; query it with `sum(metric)` and `GROUP BY order_minute,
main_category`, because background part merges are asynchronous.
