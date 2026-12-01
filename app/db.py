"""Database access: one table, one connection pool."""

import logging

from psycopg_pool import ConnectionPool

log = logging.getLogger("bookmycut.db")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS appointments (
    id             SERIAL PRIMARY KEY,
    barber         TEXT        NOT NULL,
    starts_at      TIMESTAMP   NOT NULL,
    customer_name  TEXT        NOT NULL,
    customer_phone TEXT        NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT one_customer_per_chair UNIQUE (barber, starts_at)
);
"""

# Several replicas start at the same time; the advisory lock stops their
# CREATE TABLE IF NOT EXISTS statements from racing each other.
_SCHEMA_LOCK_ID = 4242


class Database:
    def __init__(self, conninfo: str):
        # open=False: the app must start (and report "not ready") even while
        # the database is still coming up.
        self.pool = ConnectionPool(conninfo, min_size=1, max_size=5, open=False)
        self.schema_ready = False

    def open(self) -> None:
        self.pool.open(wait=False)

    def close(self) -> None:
        self.pool.close()

    def ensure_schema(self) -> None:
        if self.schema_ready:
            return
        with self.pool.connection(timeout=3) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (_SCHEMA_LOCK_ID,))
            conn.execute(SCHEMA_SQL)
        self.schema_ready = True
        log.info("database schema ready")

    def ping(self) -> None:
        self.ensure_schema()
        with self.pool.connection(timeout=2) as conn:
            conn.execute("SELECT 1")
