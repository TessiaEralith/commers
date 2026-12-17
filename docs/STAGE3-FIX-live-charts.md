# Исправление графиков и обновления данных Superset

## Что исправлено

1. Категориальная диаграмма использует `echarts_timeseries_bar`, который зарегистрирован в Superset 5.0. Вместо `echarts_bar`, которого в этой сборке нет.
2. Временной ряд оставлен на `echarts_timeseries_line`, но теперь показывает один общий ряд заказов за минуту. Разбивка по категориям вынесена в отдельную диаграмму.
3. `dataset.cache_timeout` и `chart.cache_timeout` установлены в `-1`. В Superset значение `-1` отключает кэш результатов графика; `0` означает отсутствие срока истечения кэша, а не отключение кэширования.

## Установка

Распакуйте архив в корень репозитория, согласившись на замену `superset/provision.py` и теста.

Так как `provision.py` подключён bind mount, пересобирать образ необязательно. Перезапустите Superset: bootstrap повторно выполнит идемпотентную настройку объектов.

```bash
sudo docker-compose config --quiet
python -m unittest discover -s tests -v
sudo docker-compose up -d --force-recreate superset
sudo docker-compose logs -f superset
```

После успешной инициализации обновите страницу дашборда с очисткой кэша браузера (`Ctrl+Shift+R`).

## Автообновление дашборда

В интерфейсе Superset откройте дашборд → меню `⋮` → `Set auto-refresh interval` → выберите `30 seconds`.

Интервал автообновления в UI является настройкой текущей сессии и может сбрасываться после закрытия вкладки/сессии. Он не запускает генератор, а лишь повторно запрашивает данные для графиков.

## Проверка потока данных

Логи генератора должны содержать строки `Live batch` примерно с заданным интервалом:

```bash
sudo docker-compose logs --tail=80 generator
```

Проверка свежести заказов:

```sql
SELECT
    count() AS orders_total,
    max(order_timestamp) AS latest_order,
    dateDiff('second', max(order_timestamp), now('UTC')) AS seconds_behind
FROM ecommerce.orders;
```

Проверка Materialized View:

```sql
SELECT
    sum(orders_count) AS orders_total,
    max(order_minute) AS latest_minute,
    dateDiff('minute', max(order_minute), now('UTC')) AS minutes_behind
FROM ecommerce.order_minute_agg;
```

Обе таблицы должны иметь свежие временные метки. `orders_to_minute_agg` автоматически получает данные при вставках в `orders`.
