FROM apache/superset:5.0.0

USER root
# Install the ClickHouse SQLAlchemy dialect in Superset's managed venv.
RUN . /app/.venv/bin/activate \
    && uv pip install --no-cache-dir \
        "psycopg2-binary==2.9.10" \
        "clickhouse-connect[sqlalchemy]==0.8.18"

USER superset
