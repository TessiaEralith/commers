# Real-Time E-Commerce Analytics

Потоковая аналитическая платформа для учебного интернет-магазина. Проект моделирует клиентов, пользовательские сессии и заказы, передаёт данные пакетами в ClickHouse, строит минутные агрегаты и предоставляет аналитику через Apache Superset и Jupyter Notebook.

## Содержание

- [Архитектура](#архитектура)
- [Технологии](#технологии)
- [Сервисы и порты](#сервисы-и-порты)
- [Настройка](#настройка)
- [Запуск](#запуск)
- [Проверка работы](#проверка-работы)
- [Модель данных](#модель-данных)
- [Генератор](#генератор)
- [Superset](#superset)
- [Jupyter Notebook](#jupyter-notebook)
- [Хранение и сохранность данных](#хранение-и-сохранность-данных)
- [Тесты](#тесты)
- [Структура репозитория](#структура-репозитория)
- [Безопасность](#безопасность)
- [Скриншоты для сдачи](#скриншоты-для-сдачи)

## Архитектура

```mermaid
flowchart TD
    GEN[Python Data Generator] -->|batch INSERT| CH[(ClickHouse)]
    CH --> C[customers]
    CH --> S[sessions]
    CH --> O[orders]
    O --> MV[Materialized View]
    MV --> AGG[order_minute_agg]
    CH -->|SQL / clickhouse-connect| SS[Apache Superset]
    CH -->|SQL / clickhouse-connect| JP[Jupyter Notebook]
    SS --> PG[(PostgreSQL metadata)]
    SS --> R[(Redis cache)]
    SS --> DASH[BI dashboard]
    JP --> ANALYSIS[SQL analysis and charts]
```

Python Generator создаёт три связанных потока сущностей. ClickHouse хранит исходные записи в `MergeTree`-таблицах. Materialized View реагирует на вставку в `orders` и записывает агрегаты в `SummingMergeTree`. Superset использует исходный датасет `orders` и агрегированный `order_minute_agg`; Jupyter подключается к ClickHouse напрямую.

Связи между сущностями представлены ключами `user_id` и `session_id`. Движки MergeTree не обеспечивают внешние ключи, поэтому ссылочная целостность создаётся генератором и контролируется E2E-проверкой.

## Технологии

- Python 3.12 — генератор и аналитика;
- Docker Compose — запуск сервисов;
- ClickHouse 25.8 — аналитическая СУБД;
- Apache Superset 5.0.0 — BI и интерактивный дашборд;
- PostgreSQL 17 — метаданные Superset;
- Redis 7.4 — кэш/служебное хранилище Superset;
- Jupyter Notebook/JupyterLab, pandas, clickhouse-connect, matplotlib — исследовательская аналитика.

## Сервисы и порты

| Сервис | Адрес / порт | Назначение |
|---|---|---|
| ClickHouse HTTP | `http://localhost:8123` | HTTP API, Superset и Jupyter |
| ClickHouse Native | `localhost:9000` | Нативный протокол ClickHouse |
| Apache Superset | `http://localhost:8088` | BI-интерфейс |
| JupyterLab | `http://localhost:8888` | Аналитические ноутбуки |
| PostgreSQL | `5432` внутри Docker-сети | Метаданные Superset; порт хоста не публикуется |
| Redis | `6379` внутри Docker-сети | Кэш/служебное хранилище; порт хоста не публикуется |
| Python Generator | без опубликованного порта | Фоновая генерация событий |

Порты ClickHouse, Superset и Jupyter можно изменить через переменные из `.env.example`. PostgreSQL и Redis доступны другим контейнерам по именам `postgres` и `redis` внутри сети Compose; публиковать их порты на хост обычно не требуется.

## Настройка

Требуются Docker Engine и Docker Compose. В Arch Linux команды можно выполнять через `sudo docker-compose` (как в примерах ниже) либо через `sudo docker compose`, если установлен Compose plugin.

Создай локальный файл окружения:

```bash
cp .env.example .env
```

Измени все значения `change_me_*` в `.env`. Обязательно задай:

- `CLICKHOUSE_PASSWORD`;
- `POSTGRES_PASSWORD`;
- `SUPERSET_SECRET_KEY` — длинную случайную строку;
- `SUPERSET_ADMIN_PASSWORD`;
- `JUPYTER_TOKEN`.

Пример генерации секретных значений в Linux:

```bash
python -c 'import secrets; print(secrets.token_urlsafe(48))'
```

Для каждого секрета выполни команду отдельно. Пароли в этом README намеренно не публикуются: реальные значения находятся только в локальном `.env`.

### Учётные записи

| Компонент | Имя пользователя | Пароль / токен |
|---|---|---|
| ClickHouse | значение `CLICKHOUSE_USER` (обычно `ecommerce`) | `CLICKHOUSE_PASSWORD` |
| PostgreSQL | значение `POSTGRES_USER` (обычно `superset`) | `POSTGRES_PASSWORD`; доступ только внутри Docker-сети |
| Superset | `SUPERSET_ADMIN_USERNAME` (обычно `admin`) | `SUPERSET_ADMIN_PASSWORD` |
| Jupyter | токеновая авторизация | `JUPYTER_TOKEN` |

## Запуск

Из корневой директории проекта:

```bash
sudo docker-compose config --quiet
sudo docker-compose up -d --build
sudo docker-compose ps
```

Первый запуск загружает образы, собирает Python-образы и запускает миграции Superset. ClickHouse создаёт схему при инициализации нового пустого каталога данных. Superset после миграций создаёт администратора, подключение ClickHouse, датасеты, диаграммы и дашборд. Генератор ожидает готовности ClickHouse, затем создаёт клиентскую базу, при пустой таблице выполняет стартовую историческую загрузку и переходит к непрерывной генерации.

Полезные команды:

```bash
# Состояние сервисов
sudo docker-compose ps

# Логи генератора
sudo docker-compose logs -f generator

# Логи ClickHouse
sudo docker-compose logs -f clickhouse

# Логи Superset
sudo docker-compose logs -f superset

# Логи Jupyter
sudo docker-compose logs -f jupyter

# Проверка HTTP ClickHouse
curl http://localhost:8123/ping
```

Ожидаемый ответ ClickHouse — `Ok.`.

## Проверка работы

Запусти автоматическую E2E-проверку после того, как все контейнеры станут `healthy`:

```bash
sudo python scripts/validate_stack.py
```

Проверка контролирует:

1. наличие и здоровье шести контейнеров;
2. наличие трёх основных таблиц, таблицы агрегатов и Materialized View, а также соответствие их движков;
3. наличие заказов за последние пять минут и свежесть последнего заказа;
4. совпадение количества строк `orders` с `sum(orders_count)` в `order_minute_agg`;
5. ссылочную целостность заказов по `user_id` и по паре `session_id + user_id`.

По умолчанию свежесть последнего заказа должна быть не старше 180 секунд. Порог можно изменить переменной окружения `E2E_MAX_STALENESS_SECONDS`.

Результат `PASS` подтверждает проверенные условия на момент запуска. Проверка не заменяет просмотр BI-дашборда и ручной запуск ноутбука.

## Модель данных

### `customers`

Профиль клиента: `user_id`, время регистрации, возраст, пол, тип населённого пункта, уровень лояльности и стаж аккаунта. Используется `ReplacingMergeTree` для хранения последнего состояния клиента.

### `sessions`

Пользовательские сессии: `session_id`, `user_id`, время, источник трафика, устройство, длительность, просмотренные страницы, A/B-группа, промокод и признак аномалии. Используется `MergeTree` с месячным партиционированием.

### `orders`

Заказы: `order_id`, `session_id`, `user_id`, время заказа, категория, позиции, скидка, сумма, способ оплаты, доставка, CSAT, возврат, churn и признак аномалии. Используется `MergeTree` с месячным партиционированием.

### `order_minute_agg` и `orders_to_minute_agg`

`orders_to_minute_agg` — Materialized View, срабатывающее на вставке в `orders`. Оно агрегирует число заказов, выручку, возвраты и аномалии по минуте и категории в `order_minute_agg` (`SummingMergeTree`). При чтении аддитивных показателей необходимо использовать `SUM`, например `sum(orders_count)`, а не `COUNT(*)`: одна строка агрегатной таблицы — не один заказ.

Пример корректного запроса:

```sql
SELECT
    order_minute,
    sum(orders_count) AS orders_count,
    sum(revenue_rub) AS revenue_rub
FROM ecommerce.order_minute_agg
WHERE order_minute >= now('UTC') - INTERVAL 1 DAY
GROUP BY order_minute
ORDER BY order_minute;
```

## Генератор

Генератор находится в `generator/app/` и разделён на модули:

- `config.py` — загрузка и валидация настроек;
- `dynamics.py` — суточная активность и тренды;
- `factory.py` — создание клиентов, сессий и заказов;
- `clickhouse_writer.py` — batch INSERT, повторные попытки и backoff;
- `service.py` — историческая загрузка, рабочий цикл и heartbeat;
- `main.py` — запуск и обработка сигналов остановки.

Основные переменные:

| Переменная | Назначение | Пример |
|---|---|---:|
| `GENERATOR_SEED` | Seed генератора | `42` |
| `GENERATOR_BATCH_SIZE` | Максимальный размер пакета вставки | `250` |
| `GENERATOR_INTERVAL_SECONDS` | Период рабочего цикла | `2` |
| `GENERATOR_ORDERS_PER_BATCH` | Базовое число заказов за цикл | `8` |
| `GENERATOR_ANOMALY_PROBABILITY` | Вероятность аномалии | `0.015` |
| `GENERATOR_STARTUP_BACKFILL_DAYS` | Историческая загрузка при пустой таблице | `7` |
| `GENERATOR_INITIAL_CUSTOMERS` | Начальное число клиентов | `1000` |
| `GENERATOR_BACKFILL_ORDERS_PER_DAY` | Целевой объём заказов за исторический день | `300` |
| `GENERATOR_CONVERSION_RATE` | Доля конверсионных сессий | `0.25` |
| `GENERATOR_MAX_RETRIES` | Число попыток записи | `5` |

Полный перечень находится в `.env.example` и `docs/STAGE2.md`.

Генератор создаёт синтетические данные. `is_anomaly` — контролируемая метка выброса. `csat_score` и `churn_90d` — учебные синтетические целевые признаки, а не наблюдения реальных покупателей за 90 дней.

## Superset

Открыть <http://localhost:8088> и войти с `SUPERSET_ADMIN_USERNAME` / `SUPERSET_ADMIN_PASSWORD` из `.env`.

Автоматическая инициализация создаёт подключение **E-commerce ClickHouse** и два датасета:

- `orders` — детальные заказы;
- `order_minute_agg` — агрегаты из Materialized View.

Дашборд **E-commerce | Обзор интернет-магазина** содержит четыре визуализации: минутную динамику заказов, выручку по категориям, топ-10 покупателей и KPI выручки. Есть фильтры периода и категории; автообновление дашборда настроено на 30 секунд. Для агрегированных показателей используется `SUM`, например `SUM(orders_count)`.

Ссылки на реальные скриншоты добавляются в `docs/screenshots/` (см. [инструкцию](docs/screenshots/README.md)).

## Jupyter Notebook

Открыть <http://localhost:8888>, ввести токен `JUPYTER_TOKEN` и перейти в `work/notebooks`.

Основной ноутбук: `01_ecommerce_analysis.ipynb`. Для воспроизводимого запуска выбери **Kernel → Restart Kernel and Run All Cells**. Он подключается к ClickHouse с помощью `clickhouse-connect` и выполняет SQL-анализ качества данных, временной динамики, категорий, каналов привлечения, доставки, возвратов, CSAT и аномалий. Строит графики заказов и выручки по времени, выручки по категориям и конверсии по источникам.

## Хранение и сохранность данных

Для ClickHouse и метаданных PostgreSQL используются именованные Docker volumes. Redis также использует отдельный volume. Обычная последовательность:

```bash
sudo docker-compose down
sudo docker-compose up -d --build
```

не удаляет именованные volumes.

**Не используй `docker-compose down -v` при проверке сохранности данных:** флаг `-v` удаляет volumes.

Для формальной проверки сохранности выполни инструкцию в [`docs/FINAL-CHECKLIST.md`](docs/FINAL-CHECKLIST.md): снимок счётчиков до остановки, `down` без `-v`, повторный `up`, сравнение после запуска.

## Тесты

Локальные тесты не требуют работающего Docker/ClickHouse:

```bash
python scripts/check_stage1.py
python scripts/check_stage4.py
python -m unittest discover -s tests -v
```

E2E-проверка работающей инфраструктуры:

```bash
sudo python scripts/validate_stack.py
```

Различие важно: unit-тесты проверяют код и контракты файлов; E2E-скрипт проверяет живые контейнеры и данные в ClickHouse.

## Структура репозитория

```text
.
├── clickhouse/init/              # DDL и Materialized View
├── generator/app/                # Python Data Generator
├── jupyter/notebooks/            # исследовательские ноутбуки
├── superset/                     # Dockerfile, bootstrap, provisioner, config
├── scripts/                      # проверки этапов и E2E
├── tests/                        # unit/contract tests
├── docs/                         # архитектура, этапы, приёмка
│   └── screenshots/              # реальные скриншоты для отчёта
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

## Безопасность

- Реальный `.env` не добавляется в Git.
- Не публикуй секреты, токены, пароли и строки подключения с паролями.
- PostgreSQL и Redis оставлены доступными внутри Docker-сети, без публикации их портов на хост.
- Для внешнего доступа к Superset/Jupyter нужны отдельные меры защиты: TLS, сильные секреты, ограничение доступа и корректная конфигурация CSP.

Перед отправкой репозитория проверь:

```bash
git check-ignore -v .env
git status --short
```

## Скриншоты для сдачи

Добавь реальные снимки своей запущенной системы:

- `docs/screenshots/superset-dashboard.png` — открытый дашборд Superset с фильтрами и четырьмя визуализациями;
- `docs/screenshots/jupyter-analysis.png` — ноутбук после `Run All`, с графиками и выводом по аномалиям.

Не используй макеты или демонстрационные изображения вместо результатов собственного запуска. Подробности — в `docs/screenshots/README.md`.
