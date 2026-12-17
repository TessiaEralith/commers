# Этап 3 — Apache Superset: ClickHouse, датасеты и BI-дашборд

## Что добавляется

- Автоматическая регистрация подключения `E-commerce ClickHouse` через
  `clickhouse-connect` (`clickhousedb://`, HTTP-порт 8123).
- Два физических датасета: `orders` и `order_minute_agg`.
- Сохранённые метрики выручки, количества заказов, возвратов и аномалий.
- Четыре графика: минутный временной ряд, выручка по категориям, топ-10
  покупателей и KPI выручки.
- Два нативных фильтра дашборда: период и категория товаров.
- Автообновление дашборда каждые 30 секунд. Для графиков кэширование отключено,
  чтобы новые вставки не оставались скрытыми за длительным кэшем.
- Идемпотентный bootstrap: повторный запуск обновляет созданные объекты, а не
  создаёт их копии.

Временной ряд построен именно на `order_minute_agg`, которую наполняет
`orders_to_minute_agg` в ClickHouse.

## 1. Скопировать overlay

Распакуй содержимое архива `ecommerce-realtime-analytics-stage3-superset.zip`
в корень существующего репозитория с сохранением каталогов. Не заменяй `.env`,
`docker-compose.yml`, `superset_config.py` и Dockerfile.

## 2. Обновить bootstrap и подключить provision.py

Файл `superset/bootstrap.sh` из архива заменяет одноимённый файл проекта.
Он сохраняет текущую последовательность миграций/создания администратора и
после `superset init` запускает `/app/.venv/bin/python /app/docker/provision.py`.

Добавь в существующий сервис `superset` в `docker-compose.yml` две части из
`docs/superset-service.compose.yml`:

- пять переменных `CH_HOST`, `CH_PORT`, `CH_DATABASE`, `CH_USER`, `CH_PASSWORD`
  внутрь существующего `environment`;
- bind mount `./superset/provision.py:/app/docker/provision.py:ro` внутрь
  существующего `volumes`.

Сохрани существующие `depends_on` с `condition: service_healthy` для ClickHouse,
PostgreSQL и Redis. Не публикуй внутренние порты PostgreSQL и Redis на хост без
необходимости.

## 3. Проверить и пересобрать

```bash
sudo docker-compose config --quiet
python -m unittest discover -s tests -v
sudo docker-compose up -d --build superset
```

Проверь логи bootstrap:

```bash
sudo docker-compose logs --tail=120 superset
```

Ожидаемые сообщения:

```text
[superset] Provisioning ClickHouse connection, datasets, charts and dashboard...
ClickHouse database connection ready: ...
Datasets ready: orders=..., order_minute_agg=...
Created/updated 4 charts
Dashboard ready: /superset/dashboard/ecommerce-overview/
[superset] Initialization complete; starting web server.
```

После этого:

```bash
sudo docker-compose ps
curl -i http://localhost:8088/health
```

## 4. Открыть BI-дашборд

- Superset: http://localhost:8088
- Dashboard: http://localhost:8088/superset/dashboard/ecommerce-overview/
- Логин/пароль: `SUPERSET_ADMIN_USERNAME` и `SUPERSET_ADMIN_PASSWORD` из `.env`.

В меню **Data → Databases** должно появиться `E-commerce ClickHouse`.
В **Data → Datasets** должны появиться `orders` и `order_minute_agg`.

На дашборде должны быть четыре визуализации и фильтры `Период` и
`Категория товаров`. Временной ряд берёт данные из `order_minute_agg`.

## 5. Если bootstrap завершился ошибкой

Посмотри полный traceback:

```bash
sudo docker-compose logs --tail=200 superset
```

Повторный запуск после исправления:

```bash
sudo docker-compose up -d --build superset
```

Скрипт идемпотентный: connection, datasets, charts и dashboard ищутся по
стабильным именам и slug. Данные в ClickHouse и метаданные PostgreSQL не удаляются.

## 6. Коммит

После появления дашборда и ручной проверки графиков:

```bash
git add superset/provision.py superset/bootstrap.sh \
  docs/STAGE3.md docs/superset-service.compose.yml tests/test_superset_provision.py \
  docker-compose.yml

git commit -m "feat: provision ClickHouse datasets and Superset dashboard"
```

Не добавляй `.env`.
