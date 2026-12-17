## Apache Superset BI

Superset подключается к ClickHouse через `clickhouse-connect` по внутреннему
HTTP-адресу `clickhouse:8123`. Во время запуска bootstrap автоматически создаёт
подключение, два датасета (`orders`, `order_minute_agg`), метрики и дашборд
`E-commerce | Обзор интернет-магазина`.

Дашборд содержит минутный временной ряд из Materialized View, выручку по
категориям, таблицу топ-10 покупателей и KPI суммарной выручки. Нативные фильтры
позволяют выбирать период и категории; автообновление настроено на 30 секунд.

Открыть: `http://localhost:8088/superset/dashboard/ecommerce-overview/`.
Учетные данные берутся из `SUPERSET_ADMIN_USERNAME` и
`SUPERSET_ADMIN_PASSWORD` в `.env`.
