#!/usr/bin/env bash
set -Eeuo pipefail

# The service starts only after Postgres, Redis and ClickHouse healthchecks pass.
echo "[superset] Applying metadata database migrations..."
superset db upgrade

echo "[superset] Ensuring administrator account exists..."
if superset fab list-users 2>/dev/null | awk -v target="${SUPERSET_ADMIN_USERNAME}" '
  /^username:/ {
    sub(/^username:[[:space:]]*/, "")
    if ($0 == target) found = 1
  }
  END { exit !found }
'; then
  echo "[superset] Admin '${SUPERSET_ADMIN_USERNAME}' already exists."
else
  superset fab create-admin \
    --username "${SUPERSET_ADMIN_USERNAME}" \
    --firstname "${SUPERSET_ADMIN_FIRSTNAME}" \
    --lastname "${SUPERSET_ADMIN_LASTNAME}" \
    --email "${SUPERSET_ADMIN_EMAIL}" \
    --password "${SUPERSET_ADMIN_PASSWORD}"
fi

superset init

echo "[superset] Provisioning ClickHouse connection, datasets, charts and dashboard..."
/app/.venv/bin/python /app/docker/provision.py

echo "[superset] Initialization complete; starting web server."
exec /usr/bin/run-server.sh
