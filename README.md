# Real-Time E-Commerce Analytics

Потоковая аналитическая платформа для интернет-магазина. Проект развивается
поэтапно: Python генерирует связанные данные о клиентах, сессиях и заказах;
ClickHouse хранит события и строит минутные агрегаты; Apache Superset предоставляет
BI-дашборд; Jupyter используется для исследовательской аналитики.

> Текущий коммит — этап 1: инфраструктура, схема ClickHouse и базовые образы
> Superset/Jupyter. Генератор, автоматическое создание BI-дашборда и полноценный
> аналитический ноутбук появятся в следующих этапах.

## Архитектура

```mermaid
flowchart TD
    GEN[Python Generator - stage 2] -->|batch inserts| CH[(ClickHouse)]
    CH --> C[customers]
    CH --> S[sessions]
    CH --> O[orders]
    O --> MV[Materialized View: order_minute_agg]
    CH -->|SQL| SS[Apache Superset]
    CH -->|SQL| JP[Jupyter Notebook]
    SS --> PG[(PostgreSQL metadata)]
    SS --> R[(Redis cache)]
```

`customers` и `sessions` связаны по `user_id`; `orders` содержит `user_id` и
`session_id`. MergeTree не обеспечивает внешние ключи, поэтому целостность связей
будет контролироваться генератором и аналитическими проверками.

## Сервисы и порты

| Сервис | Порт | Назначение |
|---|---:|---|
| ClickHouse HTTP | 8123 | HTTP API и BI/Notebook |
| ClickHouse Native | 9000 | Нативный протокол |
| Superset | 8088 | BI-интерфейс |
| PostgreSQL | 5432 | Метаданные Superset |
| Redis | 6379 | Кэш Superset |
| JupyterLab | 8888 | Ноутбуки |

## Требования

- Docker Engine;
- Docker Compose v2 (`docker compose`);
- свободные порты из таблицы выше либо изменение портов в `.env`.

## Запуск

```bash
cp .env.example .env
```

Отредактируй `.env`: задай уникальные пароли ClickHouse/PostgreSQL/Superset,
`SUPERSET_SECRET_KEY` и `JUPYTER_TOKEN`. Затем:

```bash
docker compose config
docker compose up -d --build
docker compose ps
```

Первый запуск может занять время из-за загрузки и сборки образов. Проверить логи:

```bash
docker compose logs -f clickhouse
docker compose logs -f superset
docker compose logs -f jupyter
```

Адреса после запуска:

- Superset: <http://localhost:8088> — логин/пароль из `SUPERSET_ADMIN_USERNAME` и `SUPERSET_ADMIN_PASSWORD`;
- JupyterLab: <http://localhost:8888> — токен из `JUPYTER_TOKEN`;
- ClickHouse: <http://localhost:8123/ping> — должен вернуть `Ok.`.

В Jupyter уже есть `00_connection_smoke_test.ipynb`, проверяющий соединение и
наличие таблиц. Для подключения к ClickHouse из Superset драйвер
`clickhouse-connect` устанавливается в образ Superset. Создание подключения,
датасетов и дашборда будет автоматизировано на этапе 3.

## Схема ClickHouse

Init-скрипт `clickhouse/init/01_schema.sql` автоматически исполняется официальным
образом ClickHouse при инициализации нового пустого каталога данных. Он создаёт:

- `ecommerce.customers` — профиль и демография клиента;
- `ecommerce.sessions` — поведение пользователя в сессии;
- `ecommerce.orders` — заказ, оплата, доставка, возвраты и целевые признаки;
- `ecommerce.order_minute_agg` — минутные агрегаты по категориям;
- `ecommerce.orders_to_minute_agg` — Materialized View, заполняющее агрегаты при вставке заказов.

В `sessions` и `orders` используется `MergeTree` с месячным партиционированием.
Для минутной витрины используется `SummingMergeTree`; при чтении нужно суммировать
метрики и группировать по минуте и категории, поскольку слияние частей асинхронно.

## Проверки этапа 1

Без Docker:

```bash
python scripts/check_stage1.py
python -m unittest discover -s tests -v
```

С Docker:

```bash
docker compose config
curl http://localhost:8123/ping
docker compose exec clickhouse clickhouse-client \
  --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" \
  --query "SHOW TABLES FROM ecommerce"
```

Если переменные не экспортированы в shell, можно проверить таблицы через HTTP,
либо выполнить команду, подставив логин и пароль из `.env`.

## Данные и volumes

ClickHouse, логи ClickHouse, метаданные PostgreSQL и Redis хранятся в именованных
volumes. Команда `docker compose down` удаляет контейнеры, но сохраняет volumes.
Команда `docker compose down -v` удаляет volumes вместе с данными — использовать
только для полного сброса тестовой среды.

## Этапы разработки

1. Инфраструктура и схема ClickHouse (текущий этап).
2. Генератор взаимосвязанных данных: сезонность, тренд, аномалии, batch insert,
   retry/backoff и graceful shutdown.
3. Superset: подключение, датасеты, четыре+ графика, KPI, фильтр и дашборд.
4. Jupyter: минимум три аналитических запроса, два графика, выявление аномалий,
   текстовые выводы.
5. E2E-проверки, скриншоты и окончательная документация.

## Безопасность

`.env` исключён из Git. Не коммить реальные пароли и не публикуй тестовые сервисы
в интернете с настройками для локальной разработки.
