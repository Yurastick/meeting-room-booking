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
| `calendar` | 9000 | заглушка производственного календаря (порт открыт для тестов) |

### Настройки (переменные окружения)

| Переменная | По умолчанию в коде | Смысл |
|---|---|---|
| `SERVICE_UTC_OFFSET_MINUTES` | `180` | часовой пояс сервиса (Москва): в нём считаются сутки availability и день календаря |
| `CALENDAR_CACHE_TTL` | `300` | сколько секунд кэшируется ответ календаря по дню (`0` — кэш выключен) |
| `BOOKING_LIMIT_SCOPE` | `employee` | лимит 5 активных броней: `employee` — на сотрудника целиком (как в брифе), `room` — на пару «сотрудник + переговорка» |

**docker compose** запускает `api` в режиме приёмочного комплекта:
`BOOKING_LIMIT_SCOPE=room`, `CALENDAR_CACHE_TTL=0` (значения по умолчанию для
сервиса `api` в `compose.yaml`). Это нужно потому, что комплект из задания
создаёт одному сотруднику (`alice`) больше пяти активных броней за один запуск
и проверяет сбой календаря сразу после успешного запроса того же дня — с
правилами брифа он падает на 18 из 43 тестов. В коде по умолчанию действуют
правила брифа; чтобы запустить и локально, и в compose ровно их, задайте в
`.env` `BOOKING_LIMIT_SCOPE=employee` и `CALENDAR_CACHE_TTL=300`
(подробнее — `DECISIONS.md`, 2.6 и 2.7).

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
curl -s "http://localhost:8000/api/v1/equipment/1/resources" \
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

- `services/` не импортирует `fastapi`, не бросает `HTTPException`, и код ошибки
  не несёт HTTP-статуса: соответствие «код → статус» задано только в
  `app/core/error_handlers.py`.
- `api/` не трогает `select()` и сессию напрямую, кроме зависимости `get_db`.
- Лимит активных броней — на сотрудника (`BOOKING_LIMIT_SCOPE=employee`),
  проверяется под advisory-блокировкой по `user_id`, а не check-then-act.
- Список броней и чтение/смена статуса — только свои: `owner_id` в списке
  обязателен для всех ролей, чужую бронь не прочитать и не отменить.
- Сутки availability и день календаря — один пояс (`service_tz()`), бронь
  «01:00 по Москве» относится к тем же суткам в обоих местах.
- Календарь: таймаут/обрыв/5xx → запасное правило «будни» + `calendar_data_stale`;
  4xx, `100`, мусор → отказ (`CALENDAR_REJECTED`, 422), бронь не создаётся.
  Кэш дней и HTTP-клиент — одни на приложение, живут в `lifespan`.
- Создание брони: чтение Idempotency-Key → закрыли транзакцию → вызвали
  календарь → новая транзакция с блокировками оборудования и сотрудника.
  Сетевой вызов не держит соединение и транзакцию.
- Непересечение броней гарантирует ограничение БД `bookings_no_time_overlap`
  (`EXCLUDE USING gist`), объявленное и в модели, и в миграции.
- `IntegrityError` разбирается по имени ограничения: пересечение слотов →
  `SLOT_TAKEN`, повтор Idempotency-Key → исходная бронь, всё остальное → 500
  с логом, а не «слот занят».

## Тесты

Приёмочные тесты из комплекта (чёрный ящик, только HTTP). Комплект пишет
одному сотруднику больше пяти броней за прогон и проверяет сбой календаря после
успешного запроса того же дня, поэтому сервис для него запускается в режиме
совместимости:

```bash
# сервис с настройками для комплекта (или те же переменные в .env)
BOOKING_LIMIT_SCOPE=room CALENDAR_CACHE_TTL=0 docker compose up --build

BASE_URL=http://localhost:8000/api/v1 \
CALENDAR_STUB_URL=http://localhost:9000 \
pytest tests/acceptance -v
```

Свои тесты (ядро, расширение, клиент календаря, фоновая очистка). Глобальный
лимит проверяется тестом, который выполняется в режиме по умолчанию (`employee`):

```bash
BASE_URL=http://localhost:8000/api/v1 \
CALENDAR_STUB_URL=http://localhost:9000 \
pytest tests -v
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
| `GET /equipment/{id}/resources` | любой авторизованный | 200, 404 |

Фильтр переговорок по оборудованию — отдельная операция расширения
`GET /equipment/{id}/resources`: контракт ядра (`GET /resources`) новыми
параметрами не расширяется.

Правило, конфликтующее с ядром: оборудование, закреплённое за переговоркой
с активной бронью, нельзя удалить — 409 `EQUIPMENT_IN_USE`, хотя сам слот
и права сотрудника при этом ни при чём. Проверка идёт под блокировкой:
удаление берёт `FOR UPDATE` на оборудовании, создание брони — `FOR SHARE`
на оборудовании комнаты, поэтому между проверкой и удалением бронь не проскочит.

## Решения

Все спорные места и компромиссы — в `DECISIONS.md`.
