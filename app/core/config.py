from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    secret_key: str
    calendar_base_url: str

    access_token_expire_minutes: int = 60

    calendar_connect_timeout: float = 2.0
    calendar_read_timeout: float = 2.0
    calendar_retries: int = 2

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
