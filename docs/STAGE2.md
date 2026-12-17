# Этап 2 — подключение Python Data Generator

## 1. Скопировать файлы

Распакуй overlay архива в корень существующего репозитория с сохранением
структуры. Он добавит полноценный `generator/` и `tests/test_generator.py`.
Не заменяй существующие `docker-compose.yml`, `.env` или Superset-файлы.

## 2. Добавить сервис в Compose

Открой `docker-compose.yml`. Внутри `services:` на том же уровне, что и
`clickhouse`, `superset` и `jupyter`, добавь содержимое
`docs/generator-service.compose.yml`.

Убедись, что сервис находится в той же сети `analytics` и зависит от
`clickhouse` с `condition: service_healthy`.

Добавь в `docker-compose.yml` сервиса генератора `stop_grace_period: 60s`, чтобы
контейнер имел время завершить пакет после SIGTERM.

## 3. Добавить переменные в .env

Добавь строки из `docs/generator-env.example` в существующий `.env` и в
`.env.example` (последний файл коммитится, `.env` — нет). Если у тебя сейчас
`GENERATOR_ORDERS_PER_BATCH=40`, для первого теста лучше поставить `8`: это
уменьшит поток примерно до нескольких заказов за пакет.

## 4. Проверить и запустить

```bash
docker compose config --quiet
python -m unittest discover -s tests -v
docker compose up -d --build generator
docker compose ps
docker compose logs -f generator
```

Первый запуск создаст стартовую клиентскую когорту и исторический backfill.
При параметрах по умолчанию это примерно 2,100–2,400 заказов за последние семь
завершённых календарных дней и около четырёх сессий на один заказ. Фактическое
число немного меняется из-за тренда и случайного дневного коэффициента. При штатном SIGTERM сервис старается завершить текущую пакетную вставку и
первичный backfill; после успешной первичной загрузки повторный запуск пропускает
backfill, если в `orders` уже есть записи.

После перехода генератора в `healthy` проверь строки:

```bash
docker compose exec clickhouse sh -c \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" \
  --query "SELECT 1 AS table_id, count() FROM ecommerce.customers UNION ALL SELECT 2, count() FROM ecommerce.sessions UNION ALL SELECT 3, count() FROM ecommerce.orders"'
```

Проверь, что Materialized View уже накапливает агрегаты:

```bash
docker compose exec clickhouse sh -c \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" \
  --query "SELECT sum(orders_count), round(sum(revenue_rub), 2), sum(anomaly_orders) FROM ecommerce.order_minute_agg"'
```

Для `SummingMergeTree` при чтении нужно использовать `sum(...)` и `GROUP BY`,
поскольку фоновые слияния частей выполняются асинхронно.

## 5. Посмотреть поток в реальном времени

```bash
docker compose logs -f generator
```

В логах должны появляться строки `Live batch: ...`; число сессий выше числа
заказов, потому что часть посетителей не оформляет заказ.

## 6. Коммит

После тестов и успешной проверки данных:

```bash
git add generator tests/test_generator.py docs/STAGE2.md docs/generator-service.compose.yml docs/generator-env.example .env.example docker-compose.yml README.md
git commit -m "feat: add streaming e-commerce data generator"
```

Не добавляй `.env` в Git. Для остановки контейнеров используй `docker compose down`,
а не `docker compose down -v`, чтобы не удалить данные ClickHouse и метаданные.
