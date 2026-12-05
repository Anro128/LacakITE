import pytest

from app.db import migrate

TABLES = {"documents", "provision_versions", "provision_replacements", "court_rulings", "chunks"}


def existing_tables(conn):
    rows = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    return {row[0] for row in rows} & TABLES


def test_up_down_up(conn):
    assert existing_tables(conn) == TABLES
    assert migrate(conn, "down") == ["0001_init"]
    assert existing_tables(conn) == set()
    assert migrate(conn, "up") == ["0001_init"]
    assert existing_tables(conn) == TABLES


def test_up_twice_changes_nothing(conn):
    assert migrate(conn, "up") == []


def test_unknown_direction(conn):
    with pytest.raises(ValueError):
        migrate(conn, "sideways")


def test_connection_has_statement_timeout(conn):
    assert conn.execute("SHOW statement_timeout").fetchone()[0] == "3s"
