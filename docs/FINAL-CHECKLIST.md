# Финальная проверка и приёмка

Этот документ предназначен для проверки перед сдачей проекта. Выполняй команды из корня репозитория. Все команды `down` ниже выполняются **без `-v`**.

## 1. Перед запуском

- [x] `.env` создан на основе `.env.example`.
- [x] Все `change_me_*` заменены реальными локальными секретами.
- [x] `.env` исключён из Git: `git check-ignore -v .env`.
- [x] Docker Compose не содержит ошибок: `sudo docker-compose config --quiet`.
- [x] Репозиторий содержит несколько осмысленных коммитов по этапам.

## 2. Запуск всех сервисов

```bash
sudo docker-compose up -d --build
sudo docker-compose ps
```

Ожидается шесть сервисов: `clickhouse`, `generator`, `postgres`, `redis`, `superset`, `jupyter`. Все должны быть `healthy`.

```bash
curl --fail http://localhost:8123/ping
curl --fail http://localhost:8088/health
```

Для Jupyter проверь открытие `http://localhost:8888` и вход по `JUPYTER_TOKEN`.

## 3. E2E-проверка

```bash
sudo python scripts/validate_stack.py
```

Скрипт проверяет здоровье контейнеров, наличие таблиц/движков, свежесть заказов, соответствие агрегата Materialized View исходным заказам и ссылочную целостность.

При `FAIL` сначала изучи логи конкретного сервиса:

```bash
sudo docker-compose logs --tail=100 generator
sudo docker-compose logs --tail=100 clickhouse
sudo docker-compose logs --tail=100 superset
```

## 4. Сохранность данных после перезапуска

Сделай снимок текущих счётчиков:

```bash
sudo python scripts/validate_stack.py snapshot --output artifacts/persistence-before.json
```

Перезапусти стек, не удаляя volumes:

```bash
sudo docker-compose down
sudo docker-compose up -d --build
```

Дождись `healthy` у контейнеров и проверь:

```bash
sudo python scripts/validate_stack.py verify --input artifacts/persistence-before.json
```

Проверка подтверждает, что счётчики клиентов, сессий, заказов и агрегатов не уменьшились. Она намеренно допускает рост счётчиков из-за продолжающейся генерации.

**Запрещено для этой проверки:** `docker-compose down -v`, `docker volume rm` и ручное удаление каталогов данных.

## 5. Superset

- [ ] Открывается `http://localhost:8088`.
- [ ] В Data → Databases присутствует `E-commerce ClickHouse`.
- [ ] Датасеты `orders` и `order_minute_agg` доступны.
- [ ] Открывается дашборд `E-commerce | Обзор интернет-магазина`.
- [ ] Есть временной ряд, разбивка по категориям, топ-10 покупателей и KPI.
- [ ] Фильтры периода и категории применяются к нужным графикам.
- [ ] Временной ряд использует агрегат Materialized View и `SUM(orders_count)`.
- [ ] После обновления страницы/интервала обновления видны новые данные.

## 6. Jupyter

- [ ] Открывается `http://localhost:8888`.
- [ ] `00_connection_smoke_test.ipynb` подключается к ClickHouse.
- [ ] `01_ecommerce_analysis.ipynb` выполняется через Kernel → Restart Kernel and Run All Cells.
- [ ] Все SQL-ячейки завершаются без ошибок.
- [ ] Построено не менее двух графиков.
- [ ] Есть текстовые наблюдения и анализ синтетических аномалий.

## 7. Скриншоты и репозиторий

Сохрани реальные изображения в `docs/screenshots/`:

- [ ] `superset-dashboard.png` — весь дашборд, по возможности вместе с фильтрами.
- [ ] `jupyter-analysis.png` — результаты ноутбука, графики и вывод по аномалиям.

Перед коммитом:

```bash
git status --short
git check-ignore -v .env
git log --oneline --decorate -10
```

Проверь, что в истории и diff нет секретов. После этого отправь изменения в GitHub/GitLab и проверь, что репозиторий доступен преподавателю.

## 8. Передача работы

- [ ] README содержит архитектуру, предметную область, инструкции, порты и правила входа.
- [ ] `.env.example` содержит полный список параметров без действующих секретов.
- [ ] README ссылается на реальные скриншоты Superset и Jupyter.
- [ ] Ссылка на репозиторий открывается без запроса доступа (либо преподавателю предоставлен доступ).
- [ ] Ссылка отправлена на требуемую почту до начала зачётной недели.

Последние пункты требуют действий владельца репозитория и не могут быть выполнены локальным скриптом.
