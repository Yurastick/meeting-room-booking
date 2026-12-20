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
| `db` | 127.0.0.1:5432 | PostgreSQL 16 (локальный порт для интеграционных тестов) |
| `calendar` | 9000 | заглушка производственного календаря (порт открыт для тестов) |

### Настройки (переменные окружения)

| Переменная | По умолчанию в коде | Смысл |
|---|---|---|
| `SERVICE_UTC_OFFSET_MINUTES` | `180` | часовой пояс сервиса (Москва): в нём считаются сутки availability и день календаря |
| `POSTGRES_HOST_PORT` | `5432` | локальный порт БД для тестов |

Лимит всегда равен пяти активным броням на сотрудника, без разбивки по
переговоркам. Достоверные ответы календаря кэшируются на срок жизни процесса;
повторный запрос того же дня не идёт в сеть, в том числе при конкуренции.
Ни одно из этих правил не отключается настройками для тестов.

Swagger `/docs` отображает `openapi.yaml` вместе с расширением. `/api/v1/health`
проверяет доступность БД.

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
├── routers/        роутеры: HTTP, коды ответов, зависимости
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
├── repositories/   запросы к базе + UnitOfWork (границы транзакции)
├── models/         таблицы SQLAlchemy
├── schemas/        Pydantic-схемы запроса и ответа
└── core/           настройки, JWT, доменные ошибки, обработчики
```

Правила, которые держим:

- `services/` не импортирует `fastapi`, не бросает `HTTPException`, и код ошибки
  не несёт HTTP-статуса: соответствие «код → статус» задано только в
  `app/core/error_handlers.py`.
- Роутеры получают сервисы через Depends; авторизация также идёт через сервис.
- SQLAlchemy-сессия и обработка ошибок БД находятся в UnitOfWork/репозиториях.
- Лимит активных броней — на сотрудника,
  проверяется под advisory-блокировкой по `user_id`, а не check-then-act.
- Список броней и чтение/смена статуса — только свои: `owner_id` в списке
  обязателен для всех ролей, чужую бронь не прочитать и не отменить.
- Сутки availability и день календаря — один пояс (`service_tz()`), бронь
  «01:00 по Москве» относится к тем же суткам в обоих местах.
- Календарь: таймаут/обрыв/5xx → запасное правило «будни» + `calendar_data_stale`;
  4xx, `100`, мусор → отказ (`CALENDAR_REJECTED`, 422), бронь не создаётся.
  Кэш дней и HTTP-клиент — одни на приложение, живут в `lifespan`.
  Блокировка по дате исключает дублирующие успешные запросы.
- Создание брони: чтение Idempotency-Key → закрыли транзакцию → вызвали
  календарь → новая транзакция с блокировкой сотрудника и повторной
  проверкой ключа → разделяемая блокировка оборудования.
  Сетевой вызов не держит соединение и транзакцию.
- Непересечение броней гарантирует ограничение БД `bookings_no_time_overlap`
  (`EXCLUDE USING gist`), объявленное и в модели, и в миграции.
  Перед вставкой есть проверка пересечения. Подтверждение и отмена берут
  блокировку записи, фоновая отмена делает условный UPDATE.
- `IntegrityError` разбирается по имени ограничения: пересечение слотов →
  `SLOT_TAKEN`, повтор Idempotency-Key → исходная бронь, всё остальное → 500
  с логом, а не «слот занят».

## Тесты

Приёмочные проверки из комплекта не изменены. В `tests/conftest.py` добавлена
изоляция: каждый HTTP-клиент запоминает созданные тестом брони и отменяет их
после теста. Фикстура `booking_payload` выбирает отдельную дату для каждой
новой тестовой комнаты, поэтому тесты отказа календаря проверяют промах кэша,
а не уже достоверный ответ. Эти изменения касаются только подготовки и уборки
данных. Их нужно отдельно обозначить при сдаче преподавателю.

Запускайте тесты на отдельной чистой тестовой базе (не на рабочих данных).
Если старый проект уже занимает порты, сначала остановите его без удаления
томов:

```bash
docker compose down
docker compose -p meeting-booking-test up -d --build
python -m pip install -r requirements-dev.txt
```

Дождитесь статуса healthy. В `.env` укажите `DATABASE_URL` на эту тестовую
PostgreSQL с тем же паролем, что в `POSTGRES_PASSWORD`: интеграционные тесты
фоновой задачи и триггера используют прямое подключение. Для остальных
достаточно HTTP. При нестандартном порте задайте `POSTGRES_HOST_PORT` и
соответствующий порт в `DATABASE_URL`.

```bash
python -m pytest tests/acceptance -v
python -m pytest tests -v
python -m pytest tests -v      # повтор без пересоздания БД
python -m ruff check .
python -m ruff format --check .
docker compose -p meeting-booking-test exec api alembic check
```

Тесты с `alice`, `bob` и `admin` освобождают созданные ими брони через API.
Новые тесты проверяют конкурентный лимит, повтор на пятой брони, кэш,
переходы статусов, реальный фоновый воркер и правило расширения напрямую в БД.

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
и права сотрудника при этом ни при чём. Сценарий берёт эксклюзивную
транзакционную advisory-блокировку PostgreSQL; бронирование — разделяемую.
Привязка и открепление берут ту же эксклюзивную блокировку. Миграция
`d3b62b90a701` добавляет statement-триггеры для того же протокола и
проверку удаления на уровне БД, даже если операция пришла напрямую через SQL.
При удалении свободного оборудования связи снимаются через ON DELETE CASCADE.

## Решения

Все спорные места и компромиссы — в `DECISIONS.md`.
