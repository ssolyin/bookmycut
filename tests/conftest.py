"""Tests run against a real PostgreSQL (docker locally, a service container in CI).

Connection settings come from the same DB_* environment variables the app uses;
the defaults below match `docker compose up db` and the CI service container.
"""

import os

os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_PORT", "5432")
os.environ.setdefault("DB_NAME", "bookmycut")
os.environ.setdefault("DB_USER", "bookmycut")
os.environ.setdefault("DB_PASSWORD", "localdev-only")
os.environ.setdefault("BARBERS", "Alex,Sam")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    with TestClient(app) as c:
        db = app.state.db
        db.ensure_schema()
        with db.pool.connection() as conn:
            conn.execute("TRUNCATE appointments RESTART IDENTITY")
        yield c
