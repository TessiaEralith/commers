"""ClickHouse connection, reads and chunked inserts with retry/backoff."""

from __future__ import annotations

import logging
from typing import Any, Sequence

import clickhouse_connect

from .config import Settings

logger = logging.getLogger(__name__)


class ClickHouseWriter:
    def __init__(self, settings: Settings, stop_event) -> None:
        self.settings = settings
        self.stop_event = stop_event
        self.should_stop = stop_event.is_set
        self.client = None

    def connect(self) -> None:
        if self.client is not None:
            try:
                self.client.close()
            except Exception:  # noqa: BLE001 - close is best-effort
                pass
        self.client = clickhouse_connect.get_client(
            host=self.settings.ch_host,
            port=self.settings.ch_port,
            username=self.settings.ch_user,
            password=self.settings.ch_password,
            database=self.settings.ch_database,
            connect_timeout=10,
            send_receive_timeout=30,
        )
        if not self.client.ping():
            raise ConnectionError("ClickHouse ping returned False")

    def wait_until_ready(self) -> None:
        attempt = 0
        while not self.should_stop():
            try:
                self.connect()
                logger.info(
                    "Connected to ClickHouse at %s:%s/%s",
                    self.settings.ch_host,
                    self.settings.ch_port,
                    self.settings.ch_database,
                )
                return
            except Exception as exc:  # noqa: BLE001 - retry any startup connection failure
                attempt += 1
                delay = self._delay(attempt)
                logger.warning("ClickHouse is not ready (%s); retrying in %.1fs", exc, delay)
                self._sleep(delay)
        raise InterruptedError("Shutdown requested while waiting for ClickHouse")

    def load_customers(self) -> list[dict[str, Any]]:
        rows = self._query_with_retry(
            """SELECT user_id, registered_at, age, gender, city_tier,
                      loyalty_level, tenure_days, is_active
               FROM customers FINAL
               ORDER BY user_id"""
        )
        columns = (
            "user_id", "registered_at", "age", "gender", "city_tier",
            "loyalty_level", "tenure_days", "is_active",
        )
        return [dict(zip(columns, row, strict=True)) for row in rows]

    def load_max_order_number(self) -> int:
        result = self._query_with_retry(
            "SELECT ifNull(max(toUInt64OrZero(extract(order_id, 'ORD_([0-9]+)'))), 0) FROM orders"
        )
        return int(result[0][0]) if result else 0

    def has_orders(self) -> bool:
        result = self._query_with_retry("SELECT count() FROM orders")
        return bool(result and int(result[0][0]) > 0)

    def insert_rows(
        self,
        table: str,
        column_names: Sequence[str],
        rows: list[list[Any]],
        batch_size: int,
    ) -> None:
        if not rows:
            return
        total_chunks = (len(rows) + batch_size - 1) // batch_size
        for chunk_index, offset in enumerate(range(0, len(rows), batch_size), start=1):
            chunk = rows[offset : offset + batch_size]
            self._insert_chunk(table, column_names, chunk)
            logger.info(
                "Inserted %d/%d rows into %s (chunk %d/%d)",
                min(offset + len(chunk), len(rows)), len(rows), table, chunk_index, total_chunks,
            )

    def _insert_chunk(self, table: str, columns: Sequence[str], rows: list[list[Any]]) -> None:
        attempt = 0
        # Once a batch has started, keep retrying its current chunk even if a
        # shutdown signal arrives. This lets the service finish the in-flight
        # batch before the main loop exits.
        while True:
            try:
                if self.client is None:
                    self.connect()
                self.client.insert(
                    table,
                    rows,
                    column_names=list(columns),
                )
                return
            except Exception as exc:  # noqa: BLE001 - network/server errors are retried
                if self.should_stop():
                    raise InterruptedError(
                        f"Shutdown requested while ClickHouse insert into {table} was failing; "
                        "the current chunk could not be confirmed"
                    ) from exc
                attempt += 1
                delay = self._delay(attempt)
                logger.exception(
                    "Insert into %s failed (attempt %d/%d): %s",
                    table, attempt, self.settings.max_retries, exc,
                )
                try:
                    self.connect()
                except Exception as reconnect_exc:  # noqa: BLE001
                    logger.warning("Reconnect failed: %s", reconnect_exc)
                if attempt >= self.settings.max_retries:
                    logger.error(
                        "Reached %d attempts for %s; retaining the current chunk and "
                        "continuing retries at the maximum backoff",
                        self.settings.max_retries, table,
                    )
                    attempt = self.settings.max_retries
                self._sleep(delay, interruptible=False)

    def _query_with_retry(self, sql: str):
        attempt = 0
        while not self.should_stop():
            try:
                if self.client is None:
                    self.connect()
                return self.client.query(sql).result_rows
            except Exception as exc:  # noqa: BLE001
                attempt += 1
                delay = self._delay(attempt)
                logger.warning("ClickHouse query failed (%d/%d): %s", attempt, self.settings.max_retries, exc)
                try:
                    self.connect()
                except Exception as reconnect_exc:  # noqa: BLE001
                    logger.warning("Reconnect failed: %s", reconnect_exc)
                if attempt >= self.settings.max_retries:
                    attempt = self.settings.max_retries
                self._sleep(delay)
        raise InterruptedError("Shutdown requested while querying ClickHouse")

    def close(self) -> None:
        if self.client is not None:
            try:
                self.client.close()
            except Exception:  # noqa: BLE001
                logger.exception("Error while closing ClickHouse client")

    def _delay(self, attempt: int) -> float:
        exponent = min(max(0, attempt - 1), 16)
        exponential = self.settings.backoff_base_seconds * (2 ** exponent)
        return min(exponential, self.settings.backoff_max_seconds)

    def _sleep(self, seconds: float, *, interruptible: bool = True) -> None:
        # Startup/query waits can be interrupted. During an in-flight batch,
        # finish retrying the pending insert before honoring shutdown.
        if interruptible:
            self.stop_event.wait(seconds)
        else:
            import time

            time.sleep(seconds)
