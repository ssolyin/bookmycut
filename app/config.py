"""All configuration comes from environment variables, never from the image."""

import os
from dataclasses import dataclass, field

from psycopg.conninfo import make_conninfo


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    shop_name: str = field(default_factory=lambda: _env("SHOP_NAME", "BookMyCut Barbers"))
    barbers: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            b.strip() for b in _env("BARBERS", "Alex,Sam,Max").split(",") if b.strip()
        )
    )
    open_hour: int = field(default_factory=lambda: int(_env("OPEN_HOUR", "9")))
    close_hour: int = field(default_factory=lambda: int(_env("CLOSE_HOUR", "18")))
    slot_minutes: int = field(default_factory=lambda: int(_env("SLOT_MINUTES", "30")))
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
