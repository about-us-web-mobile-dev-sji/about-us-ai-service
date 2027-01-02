from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class DatabaseSettings(BaseSettings):

    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str | None = None
    db_host: str = "localhost"
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_name: str = "about_us_ai_service"
    db_user: str = "postgres"
    db_password: SecretStr | None = None
    supabase_url: str | None = None
    gemini_api_key: SecretStr | None = None
    embedding_model: str = "gemini-embedding-001"
    ocr_model: str = "gemini-3.8-flash"
    chat_model: str = "gemini-flash-lite-latest"
    # Distance cosinus maximale (0 à 2) d'un passage trouvé par la recherche vectorielle.
    # APP_SEARCH_MAX_DISTANCE=off (ou vide) : pas de seuil. La recherche plein texte n'a pas de seuil.
    search_max_distance: float | None = Field(default=0.38, gt=0, le=2)
    allow_local_test_auth: bool = False
    local_test_upload_dir: Path = Path(".local_test_uploads")
    run_worker_in_api: bool = False

    @field_validator("search_max_distance", mode="before")
    @classmethod
    def disable_empty_search_threshold(cls, value: object) -> object:
        if isinstance(value, str) and value.strip().lower() in {"", "off", "none"}:
            return None
        return value

    @model_validator(mode="after")
    def validate_database_configuration(self) -> "DatabaseSettings":
        if self.database_url is None and self.db_password is None:
            raise ValueError(
                "Set APP_DATABASE_URL or configure APP_DB_PASSWORD "
                "to connect to PostgreSQL"
            )
        return self

    @property
    def allowed_source_hosts(self) -> frozenset[str]:
        host = urlsplit(self.supabase_url).hostname if self.supabase_url else None
        return frozenset({host.lower()}) if host else frozenset()

    @property
    def sqlalchemy_database_url(self) -> str:
        if self.database_url is not None:
            url = self.database_url

            if url.startswith("postgresql://"):
                url = url.replace(
                    "postgresql://",
                    "postgresql+asyncpg://",
                    1,
                )
            elif url.startswith("postgres://"):
                url = url.replace(
                    "postgres://",
                    "postgresql+asyncpg://",
                    1,
                )

            return url

        assert self.db_password is not None

        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        ).render_as_string(hide_password=False)


class Settings(DatabaseSettings):
    internal_api_token: SecretStr = Field(min_length=16)


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_database_settings() -> DatabaseSettings:
    return DatabaseSettings()
