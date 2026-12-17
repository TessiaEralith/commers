#!/usr/bin/env python3
"""Static completeness checks for stage 1 (does not require Docker)."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    "docker-compose.yml",
    ".env.example",
    "clickhouse/init/01_schema.sql",
    "superset/Dockerfile",
    "superset/bootstrap.sh",
    "superset/superset_config.py",
    "jupyter/Dockerfile",
    "jupyter/requirements.txt",
    "jupyter/notebooks/00_connection_smoke_test.ipynb",
    "tests/test_schema_contract.py",
]

missing = [path for path in REQUIRED if not (ROOT / path).is_file() or (ROOT / path).stat().st_size == 0]
if missing:
    print("Missing or empty files:")
    for path in missing:
        print(f"  - {path}")
    sys.exit(1)

print(f"Stage 1 files OK ({len(REQUIRED)} required files checked).")
print("Run 'python -m unittest discover -s tests -v' for schema contract tests.")
print("Run 'docker compose config' to validate the rendered Compose configuration.")
