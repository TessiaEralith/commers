#!/usr/bin/env python3
"""End-to-end and persistence checks for the e-commerce analytics stack.

Uses only the Python standard library. Run with Docker permissions, e.g.:
    sudo python scripts/validate_stack.py
    sudo python scripts/validate_stack.py snapshot --output artifacts/before.json
    # docker-compose down && docker-compose up -d --build
    sudo python scripts/validate_stack.py verify --input artifacts/before.json

Set COMPOSE_COMMAND='docker compose' when using the Compose v2 plugin.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
COMPOSE_COMMAND = shlex.split(os.getenv("COMPOSE_COMMAND", "docker-compose"))

CONTAINERS: dict[str, str] = {
    "ClickHouse": "ecommerce-clickhouse",
    "PostgreSQL metadata": "ecommerce-superset-postgres",
    "Redis": "ecommerce-superset-redis",
    "Apache Superset": "ecommerce-superset",
    "Jupyter": "ecommerce-jupyter",
    "Python generator": "ecommerce-generator",
}

REQUIRED_ENGINES: dict[str, tuple[str, ...]] = {
    "customers": ("ReplacingMergeTree",),
    "sessions": ("MergeTree",),
    "orders": ("MergeTree",),
    "order_minute_agg": ("SummingMergeTree",),
    "orders_to_minute_agg": ("MaterializedView",),
}

METRICS_QUERY = """
SELECT
    (SELECT count() FROM ecommerce.customers) AS customers,
    (SELECT count() FROM ecommerce.sessions) AS sessions,
    (SELECT count() FROM ecommerce.orders) AS orders,
    (SELECT ifNull(sum(orders_count), 0) FROM ecommerce.order_minute_agg) AS aggregate_orders,
    (SELECT countIf(order_timestamp >= now('UTC') - INTERVAL 5 MINUTE)
       FROM ecommerce.orders) AS orders_last_5m,
    (SELECT if(count() = 0, 999999,
               dateDiff('second', max(order_timestamp), now('UTC')))
       FROM ecommerce.orders) AS seconds_since_latest_order
FORMAT JSONEachRow
""".strip()

LINKS_QUERY = """
SELECT
    (SELECT count()
       FROM ecommerce.orders AS o
       LEFT ANTI JOIN ecommerce.customers AS c ON o.user_id = c.user_id)
       AS missing_customer_links,
    (SELECT count()
       FROM ecommerce.orders AS o
       LEFT ANTI JOIN ecommerce.sessions AS s
         ON o.session_id = s.session_id AND o.user_id = s.user_id)
       AS missing_session_links,
    (SELECT count() FROM (
        SELECT session_id
        FROM ecommerce.sessions
        GROUP BY session_id
        HAVING count() > 1
    )) AS duplicate_session_ids
FORMAT JSONEachRow
""".strip()


def run_command(args: list[str], *, timeout: int = 45) -> str:
    result = subprocess.run(
        args,
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        details = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(args)}\n{details}")
    return result.stdout.strip()


def compose(*args: str, timeout: int = 45) -> str:
    if not COMPOSE_COMMAND:
        raise RuntimeError("COMPOSE_COMMAND is empty")
    return run_command([*COMPOSE_COMMAND, *args], timeout=timeout)


def clickhouse_query(query: str, *, timeout: int = 45) -> str:
    # Variables are expanded inside the ClickHouse container, not on the host.
    shell_command = (
        'clickhouse-client '
        '--user "$CLICKHOUSE_USER" '
        '--password "$CLICKHOUSE_PASSWORD" '
        '--database ecommerce '
        '--format JSONEachRow '
        f'--query {shlex.quote(query)}'
    )
    return compose("exec", "-T", "clickhouse", "sh", "-c", shell_command, timeout=timeout)


def clickhouse_json(query: str) -> dict[str, Any]:
    output = clickhouse_query(query)
    if not output:
        raise RuntimeError("ClickHouse query returned no rows")
    try:
        return json.loads(output.splitlines()[0])
    except (json.JSONDecodeError, IndexError) as exc:
        raise RuntimeError(f"Cannot parse ClickHouse JSONEachRow response: {output!r}") from exc


def inspect_container(name: str) -> tuple[str, str]:
    output = run_command([
        "docker", "inspect", "--format",
        "{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}",
        name,
    ])
    status, _, health = output.partition("|")
    return status, health or "unknown"


def check_containers() -> None:
    print("\n[1/5] Container health")
    failures: list[str] = []
    for label, name in CONTAINERS.items():
        try:
            status, health = inspect_container(name)
            okay = status == "running" and health == "healthy"
            print(f"  {'OK' if okay else 'FAIL':4} {label}: state={status}, health={health}")
            if not okay:
                failures.append(f"{name}: {status}/{health}")
        except RuntimeError as exc:
            print(f"  FAIL {label}: {exc}")
            failures.append(name)
    if failures:
        raise RuntimeError("Unhealthy or missing containers: " + ", ".join(failures))


def check_schema() -> None:
    print("\n[2/5] ClickHouse schema and engines")
    query = """
    SELECT name, engine
    FROM system.tables
    WHERE database = 'ecommerce'
    FORMAT JSONEachRow
    """.strip()
    output = clickhouse_query(query)
    found: dict[str, str] = {}
    for line in output.splitlines():
        if line.strip():
            row = json.loads(line)
            found[str(row["name"])] = str(row["engine"])

    missing = sorted(set(REQUIRED_ENGINES) - set(found))
    if missing:
        raise RuntimeError("Missing ClickHouse objects: " + ", ".join(missing))

    for name, allowed_engines in REQUIRED_ENGINES.items():
        engine = found[name]
        if engine not in allowed_engines:
            raise RuntimeError(
                f"Unexpected engine for {name}: {engine}; expected one of {allowed_engines}"
            )
        print(f"  OK {name}: {engine}")


def collect_metrics() -> dict[str, int]:
    row = clickhouse_json(METRICS_QUERY)
    return {key: int(value or 0) for key, value in row.items()}


def check_data_and_materialized_view() -> dict[str, int]:
    print("\n[3/5] Data volume, stream freshness and Materialized View")
    metrics = collect_metrics()
    for key in ("customers", "sessions", "orders", "aggregate_orders", "orders_last_5m", "seconds_since_latest_order"):
        print(f"  {key}: {metrics[key]}")

    if metrics["customers"] <= 0 or metrics["sessions"] <= 0 or metrics["orders"] <= 0:
        raise RuntimeError("One or more core tables are empty")
    if metrics["aggregate_orders"] != metrics["orders"]:
        raise RuntimeError(
            "Materialized View total does not match orders: "
            f"orders={metrics['orders']}, aggregate={metrics['aggregate_orders']}"
        )
    if metrics["orders_last_5m"] <= 0:
        raise RuntimeError("No orders were inserted during the last five minutes")
    max_staleness = int(os.getenv("E2E_MAX_STALENESS_SECONDS", "180"))
    if metrics["seconds_since_latest_order"] > max_staleness:
        raise RuntimeError(
            f"Latest order is {metrics['seconds_since_latest_order']}s old "
            f"(limit {max_staleness}s); check generator logs"
        )
    return metrics


def check_relationships() -> None:
    print("\n[4/5] Referential integrity (orders -> customers/sessions)")
    row = clickhouse_json(LINKS_QUERY)
    for key, value in row.items():
        print(f"  {key}: {value}")
        if int(value) != 0:
            raise RuntimeError(f"Referential integrity check failed: {key}={value}")


def save_snapshot(path: Path) -> None:
    print("\n[Snapshot] Collecting persistent row counters")
    metrics = collect_metrics()
    payload = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "metrics": {
            key: metrics[key]
            for key in ("customers", "sessions", "orders", "aggregate_orders")
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"  Saved: {path}")
    for key, value in payload["metrics"].items():
        print(f"  {key}: {value}")


def verify_snapshot(path: Path) -> None:
    print("\n[Persistence] Comparing current data with pre-restart snapshot")
    before_payload = json.loads(path.read_text(encoding="utf-8"))
    before = before_payload["metrics"]
    after = collect_metrics()
    failures: list[str] = []
    for key in ("customers", "sessions", "orders", "aggregate_orders"):
        previous = int(before[key])
        current = int(after[key])
        okay = current >= previous
        print(f"  {'OK' if okay else 'FAIL':4} {key}: before={previous}, after={current}")
        if not okay:
            failures.append(f"{key} decreased from {previous} to {current}")
    if failures:
        raise RuntimeError("Persistence verification failed: " + "; ".join(failures))
    print("  Persistence check passed: named volumes retained the data.")


def run_audit() -> None:
    print("E-commerce analytics: end-to-end validation")
    check_containers()
    check_schema()
    metrics = check_data_and_materialized_view()
    check_relationships()
    print("\n[5/5] Final result")
    print("  PASS: all services, schema, stream, MV and data relationships are healthy")
    print(f"  Current orders: {metrics['orders']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action")
    snapshot = sub.add_parser("snapshot", help="save counts before docker-compose down")
    snapshot.add_argument("--output", type=Path, default=Path("artifacts/persistence-before.json"))
    verify = sub.add_parser("verify", help="verify counts after docker-compose up")
    verify.add_argument("--input", type=Path, default=Path("artifacts/persistence-before.json"))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.action == "snapshot":
            save_snapshot(args.output)
        elif args.action == "verify":
            verify_snapshot(args.input)
        else:
            run_audit()
    except (RuntimeError, OSError, KeyError, ValueError, json.JSONDecodeError) as exc:
        print(f"\nFAIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
