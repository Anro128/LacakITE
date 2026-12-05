import psycopg
import pytest
from pydantic import PostgresDsn

from app.db import create_api_user, migrate

TABLES = {"documents", "provision_versions", "provision_replacements", "court_rulings", "chunks"}


def existing_tables(conn):
    rows = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    return {row[0] for row in rows} & TABLES


def test_up_down_up(conn):
    assert existing_tables(conn) == TABLES
    assert migrate(conn, "down") == ["0002_readonly_role"]
    assert migrate(conn, "down") == ["0001_init"]
    assert existing_tables(conn) == set()
    assert migrate(conn, "up") == ["0001_init", "0002_readonly_role"]
    assert existing_tables(conn) == TABLES


def test_up_twice_changes_nothing(conn):
    assert migrate(conn, "up") == []


def test_unknown_direction(conn):
    with pytest.raises(ValueError):
        migrate(conn, "sideways")


def test_connection_has_statement_timeout(conn):
    assert conn.execute("SHOW statement_timeout").fetchone()[0] == "3s"


def test_readonly_role_can_read_but_not_write(conn):
    conn.execute("SET LOCAL ROLE lacakite_readonly")
    conn.execute("SELECT count(*) FROM provision_versions").fetchone()
    for statement in ("DELETE FROM provision_versions", "UPDATE chunks SET text = 'x'"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute(statement)


def test_api_user_is_created_with_read_only_membership(conn):
    url = PostgresDsn("postgresql://lacakite_test_api:pw123@localhost/x")
    assert create_api_user(conn, url) == create_api_user(conn, url) == "lacakite_test_api"
    assert conn.execute(
        "SELECT pg_has_role('lacakite_test_api', 'lacakite_readonly', 'member')"
    ).fetchone()[0]


@pytest.mark.parametrize("url", ["postgresql://onlyuser@localhost/x", "postgresql://localhost/x"])
def test_api_user_needs_credentials(conn, url):
    with pytest.raises(ValueError):
        create_api_user(conn, PostgresDsn(url))


def test_api_user_must_differ_from_the_ingestion_user(conn):
    with pytest.raises(ValueError, match="different user"):
        create_api_user(conn, PostgresDsn(f"postgresql://{conn.info.user}:pw@localhost/x"))
