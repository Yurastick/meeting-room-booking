from datetime import timedelta
from datetime import timezone as dt_timezone

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    secret_key: str
    calendar_base_url: str

    access_token_expire_minutes: int = 60

    # Часовой пояс сервиса (фиксированное смещение от UTC, по умолчанию Москва):
    # в нём считаются «сутки» доступности и день, который проверяется
    # по производственному календарю. Обе подсистемы обязаны использовать один
    # и тот же пояс.
    service_utc_offset_minutes: int = 180

    calendar_connect_timeout: float = 2.0
    calendar_read_timeout: float = 2.0
    calendar_retries: int = 2
    # Кэш ответов календаря живёт на уровне процесса (один клиент на приложение).
    # 0 — кэш выключен.
    calendar_cache_ttl: float = 300.0

    # Область лимита активных броней: employee — на сотрудника целиком (как в
    # брифе), room — на пару «сотрудник + переговорка» (режим для приёмочного
    # комплекта, который создаёт одному сотруднику больше пяти броней за прогон).
    booking_limit_scope: str = "employee"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()


def service_tz() -> dt_timezone:
    """Часовой пояс сервиса — один на календарь и на availability."""
    return dt_timezone(timedelta(minutes=settings.service_utc_offset_minutes))
