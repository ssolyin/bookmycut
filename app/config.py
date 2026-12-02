"""All configuration comes from environment variables, never from the image."""

import os
from dataclasses import dataclass, field

from psycopg.conninfo import make_conninfo


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    # Which booking-platform adapters are switched on (each is a mock for now).
    providers: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            p.strip()
            for p in _env("ENABLED_PROVIDERS", "altegio,booksy,easyweek").split(",")
            if p.strip()
        )
    )
    # Share of slots the mock adapters report as already taken in the shop's system.
    mock_busy_percent: int = field(default_factory=lambda: int(_env("MOCK_BUSY_PERCENT", "40")))
    search_limit: int = field(default_factory=lambda: int(_env("SEARCH_LIMIT", "40")))
    log_level: str = field(default_factory=lambda: _env("LOG_LEVEL", "INFO"))

    db_host: str = field(default_factory=lambda: _env("DB_HOST", "localhost"))
    db_port: int = field(default_factory=lambda: int(_env("DB_PORT", "5432")))
    db_name: str = field(default_factory=lambda: _env("DB_NAME", "bookmycut"))
    db_user: str = field(default_factory=lambda: _env("DB_USER", "bookmycut"))
    # No default password: it must come from the environment (a Secret in Kubernetes).
    db_password: str = field(default_factory=lambda: _env("DB_PASSWORD", ""))

    @property
    def conninfo(self) -> str:
        # make_conninfo quotes values, so passwords with spaces or quotes work.
        return make_conninfo(
            host=self.db_host,
            port=self.db_port,
            dbname=self.db_name,
            user=self.db_user,
            password=self.db_password,
            connect_timeout=3,
        )


def get_settings() -> Settings:
    return Settings()
