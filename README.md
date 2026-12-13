# Сервис бронирования переговорок

Backend-сервис на FastAPI: сотрудники бронируют переговорки на четверть часа,
администратор управляет переговорками и справочником оборудования.

Контракт ядра — `openapi.yaml`. Расширение (оборудование) описано там же,
отдельным тегом `equipment`.

## Стек

- Python 3.12, FastAPI, Pydantic v2
- PostgreSQL 16, SQLAlchemy 2.x (async) + `asyncpg`
- Alembic (схема поднимается с нуля)
- `httpx.AsyncClient` для производственного календаря (`isdayoff.ru` и заглушка)

## Запуск одной командой

```bash
cp .env.example .env      # и подставьте свои POSTGRES_PASSWORD / SECRET_KEY
docker compose up --build
```

Поднимаются три сервиса:

| Сервис | Порт | Что это |
|---|---|---|
| `api` | 8000 | сам сервис, Swagger на `/docs` |
| `db` | — | PostgreSQL 16 |
| `calendar` | — | заглушка производственного календаря |

Миграции (`alembic upgrade head`) и сид пользователей применяются при старте
контейнера `api`. Перезапуск без пересоздания базы:

```bash
docker compose up --build
```

Остановка:

```bash
docker compose down          # база сохраняется в томе pgdata
docker compose down -v       # вместе с данными
```

### Пользователи из сида

| Логин | Пароль | Роль |
|---|---|---|
| `alice` | `alice-secret` | сотрудник |
| `bob` | `bob-secret` | сотрудник |
| `admin` | `admin-secret` | администратор |

## Пример запросов

```bash
# 1. Токен
TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/token \
  -H 'Content-Type: application/json' \
  -d '{"username": "alice", "password": "alice-secret"}' | jq -r .access_token)

# 2. Переговорка (создаёт администратор)
curl -s -X POST http://localhost:8000/api/v1/resources \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"name": "Альфа", "capacity": 6}'

# 3. Оборудование и его привязка к переговорке
curl -s -X POST http://localhost:8000/api/v1/equipment \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"name": "Проектор Epson"}'

curl -s -X POST http://localhost:8000/api/v1/resources/1/equipment \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"equipment_id": 1}'

# 4. Бронь
curl -s -X POST http://localhost:8000/api/v1/bookings \
  -H "Authorization: Bearer $TOKEN" \
  -H "Idempotency-Key: $(uuidgen)" \
  -H 'Content-Type: application/json' \
  -d '{"resource_id": 1, "starts_at": "2026-12-21T10:00:00+03:00",
       "ends_at": "2026-12-21T11:00:00+03:00", "comment": "Ретро"}'

# 5. Подтверждение и отмена
curl -s -X POST http://localhost:8000/api/v1/bookings/1/confirm -H "Authorization: Bearer $TOKEN"
curl -s -X POST http://localhost:8000/api/v1/bookings/1/cancel  -H "Authorization: Bearer $TOKEN"

# 6. Свободные интервалы и фильтр по оборудованию
curl -s "http://localhost:8000/api/v1/resources/1/availability?date=2026-12-21" \
  -H "Authorization: Bearer $TOKEN"
curl -s "http://localhost:8000/api/v1/resources?equipment_id=1" \
  -H "Authorization: Bearer $TOKEN"
```

## Слои

```
app/
├── api/            роутеры: HTTP, коды ответов, зависимости
│   ├── auth.py
│   ├── resources.py
│   ├── bookings.py
│   ├── equipment.py
│   └── dependencies.py
├── services/       сценарии и бизнес-правила, про HTTP не знают
│   ├── booking.py
│   ├── booking_cleanup.py
│   ├── resource.py
│   ├── availability.py
│   ├── equipment.py
│   ├── auth.py
│   └── calendar.py
├── repositories/   запросы к базе, без commit()
├── models/         таблицы SQLAlchemy
├── schemas/        Pydantic-схемы запроса и ответа
└── core/           настройки, JWT, доменные ошибки, обработчики
```

Правила, которые держим:

- `services/` не импортирует `fastapi`, не бросает `HTTPException` и не выбирает
  HTTP-код: доменные исключения из `app/core/errors.py` переводятся в ответы
  одним обработчиком (`app/core/error_handlers.py`).
- `api/` не трогает `select()` и сессию напрямую, кроме зависимости `get_db`.
- Транзакция — один сценарий сервиса: `commit()` в конце сценария, не в репозитории.
- Непересечение броней гарантирует ограничение БД
  `bookings_no_time_overlap` (`EXCLUDE USING gist`), а не проверка в коде.

## Тесты

Приёмочные тесты из комплекта (чёрный ящик, только HTTP):

```bash
BASE_URL=http://localhost:8000/api/v1 \
CALENDAR_STUB_URL=http://localhost:9000 \
pytest tests/acceptance -v
```

Свои тесты (ядро и расширение):

```bash
BASE_URL=http://localhost:8000/api/v1 \
CALENDAR_STUB_URL=http://localhost:9000 \
pytest tests/test_extension.py tests/test_core_extra.py -v
```

## Запуск без docker

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt   # Windows
# .venv/bin/pip install -r requirements-dev.txt                             # Linux/macOS

# база: PostgreSQL 16, база meeting_booking, .env с DATABASE_URL

alembic upgrade head
python seed.py

uvicorn stub_calendar.main:app --port 9000          # заглушка календаря
uvicorn app.main:app --port 8000                    # сервис
```

## Расширение: оборудование

Справочник оборудования и связь «переговорка — оборудование».

| Операция | Кто | Коды |
|---|---|---|
| `GET /equipment` | любой авторизованный | 200 |
| `POST /equipment` | admin | 201, 409 `EQUIPMENT_ALREADY_EXISTS` |
| `DELETE /equipment/{id}` | admin | 204, 409 `EQUIPMENT_IN_USE` |
| `GET /resources/{id}/equipment` | любой авторизованный | 200 |
| `POST /resources/{id}/equipment` | admin | 201, 409 `EQUIPMENT_ALREADY_ATTACHED` |
| `DELETE /resources/{id}/equipment/{equipment_id}` | admin | 204, 404 |
| `GET /resources?equipment_id=` | любой авторизованный | 200 |

Правило, конфликтующее с ядром: оборудование, закреплённое за переговоркой
с активной бронью, нельзя удалить — 409 `EQUIPMENT_IN_USE`, хотя сам слот
и права сотрудника при этом ни при чём.

## Решения

Все спорные места и компромиссы — в `DECISIONS.md`.
