import os

import pytest

from app.db import connect, migrate


@pytest.fixture
def conn():
    """Real PostgreSQL. Everything, including migrations, is rolled back after each test."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.fail("TEST_DATABASE_URL is not set (run: uv run --env-file .env pytest)")
    with connect(url) as connection:
        with connection.transaction(force_rollback=True):
            migrate(connection, "up")
            yield connection
