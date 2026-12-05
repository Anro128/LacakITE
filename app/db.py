"""Database connection and SQL migrations: python -m app.db up|down|api-user"""

import sys
from pathlib import Path

import psycopg
from psycopg import sql
from pydantic import PostgresDsn

from app.config import ApiUserSettings, load_settings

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


def create_api_user(conn: psycopg.Connection, url: PostgresDsn) -> str:
    """Create or update the API login, which can only read. Run after migrating."""
    host = url.hosts()[0]
    name, password = host["username"], host["password"]
    if not name or not password:
        raise ValueError("API_DATABASE_URL needs a user and a password")
    if name == conn.info.user:
        raise ValueError("API_DATABASE_URL must use a different user than DATABASE_URL")
    user = sql.Identifier(name)
    with conn.transaction():
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone()
        verb = sql.SQL("ALTER" if exists else "CREATE")
        conn.execute(
            sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(verb, user, sql.Literal(password))
        )
        conn.execute(sql.SQL("GRANT lacakite_readonly TO {}").format(user))
        conn.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(user))
    return name


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: python -m app.db up|down|api-user")
    if sys.argv[1] == "api-user":
        settings = load_settings(ApiUserSettings)
        with connect(str(settings.database_url)) as conn:
            print("ready:", create_api_user(conn, settings.api_database_url))
        return
    with connect(str(load_settings().database_url)) as conn:
        print(migrate(conn, sys.argv[1]) or "nothing to do")


if __name__ == "__main__":
    main()
