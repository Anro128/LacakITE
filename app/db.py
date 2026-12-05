"""Database connection and SQL migrations: python -m app.db up|down"""

import sys
from pathlib import Path

import psycopg

from app.config import load_settings

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"
TIMEOUT_SECONDS = 3


def connect(url: str) -> psycopg.Connection:
    return psycopg.connect(
        url,
        connect_timeout=TIMEOUT_SECONDS,
        options=f"-c statement_timeout={TIMEOUT_SECONDS * 1000}",
    )


def migrate(conn: psycopg.Connection, direction: str) -> list[str]:
    """Apply all pending migrations (up) or revert the latest one (down)."""
    if direction not in ("up", "down"):
        raise ValueError("direction must be 'up' or 'down'")
    changed = []
    with conn.transaction():
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY)")
        applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
        if direction == "up":
            for path in sorted(MIGRATIONS.glob("*.up.sql")):
                version = path.name.removesuffix(".up.sql")
                if version not in applied:
                    conn.execute(path.read_text(encoding="utf-8"))
                    conn.execute("INSERT INTO schema_migrations VALUES (%s)", (version,))
                    changed.append(version)
        elif applied:
            version = max(applied)
            conn.execute((MIGRATIONS / f"{version}.down.sql").read_text(encoding="utf-8"))
            conn.execute("DELETE FROM schema_migrations WHERE version = %s", (version,))
            changed.append(version)
    return changed


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: python -m app.db up|down")
    with connect(str(load_settings().database_url)) as conn:
        print(migrate(conn, sys.argv[1]) or "nothing to do")


if __name__ == "__main__":
    main()
