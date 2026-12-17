# Этап 5. Финальная интеграция и документация

Этап завершает реализацию проекта: обновляет корневой README, приводит `.env.example` к полному перечню параметров, добавляет автоматическую E2E-проверку, проверку сохранности данных после `docker-compose down`/`up` и приёмочный чек-лист.

## E2E-скрипт

`scripts/validate_stack.py` использует только стандартную библиотеку Python и Docker CLI. Он проверяет шесть контейнеров, пять объектов ClickHouse с ожидаемыми движками, свежесть заказа, соответствие агрегата сумме `orders_count` и связи заказа с клиентом/сессией.

По умолчанию Compose CLI — `docker-compose`, как в текущей рабочей среде проекта. Для Compose plugin можно задать `COMPOSE_COMMAND='docker compose'`.

```bash
sudo python scripts/validate_stack.py
```

Скрипт не останавливает сервисы, не меняет схему и не удаляет данные.

## Проверка volumes

До перезапуска сохранить счётчики:

```bash
sudo python scripts/validate_stack.py snapshot --output artifacts/persistence-before.json
```

Перезапустить стек **без `-v`**:

```bash
sudo docker-compose down
sudo docker-compose up -d --build
```

После перехода сервисов в healthy:

```bash
sudo python scripts/validate_stack.py verify --input artifacts/persistence-before.json
```

Рост счётчиков допускается, уменьшение означает провал проверки.

## Важно

Unit-тесты и проверка синтаксиса не являются доказательством работы всех контейнеров. Финальные E2E-команды должны быть выполнены на машине, где запущен проект. Реальные скриншоты добавляет автор после запуска Superset и Jupyter; в архив не включены искусственные изображения.
