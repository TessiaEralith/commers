"""Superset runtime configuration. All credentials are injected via env vars."""

import os
from urllib.parse import quote_plus

SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]

pg_user = quote_plus(os.environ["POSTGRES_USER"])
pg_password = quote_plus(os.environ["POSTGRES_PASSWORD"])
pg_host = os.environ.get("POSTGRES_HOST", "postgres")
pg_port = os.environ.get("POSTGRES_PORT", "5432")
pg_database = quote_plus(os.environ["POSTGRES_DB"])
SQLALCHEMY_DATABASE_URI = (
    f"postgresql+psycopg2://{pg_user}:{pg_password}@"
    f"{pg_host}:{pg_port}/{pg_database}"
)

CACHE_CONFIG = {
    "CACHE_TYPE": "RedisCache",
    "CACHE_DEFAULT_TIMEOUT": 300,
    "CACHE_KEY_PREFIX": "ecommerce_superset_",
    "CACHE_REDIS_HOST": os.environ.get("REDIS_HOST", "redis"),
    "CACHE_REDIS_PORT": int(os.environ.get("REDIS_PORT", "6379")),
    "CACHE_REDIS_DB": 1,
}
DATA_CACHE_CONFIG = {
    **CACHE_CONFIG,
    "CACHE_KEY_PREFIX": "ecommerce_superset_data_",
    "CACHE_DEFAULT_TIMEOUT": 300,
}

ROW_LIMIT = 50000
SQLLAB_TIMEOUT = 300
SUPERSET_WEBSERVER_TIMEOUT = 300
TALISMAN_ENABLED = False
WTF_CSRF_ENABLED = True

FEATURE_FLAGS = {
    "ENABLE_TEMPLATE_PROCESSING": True,
}
