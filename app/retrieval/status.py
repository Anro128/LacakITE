"""Status lookup by date (prd.md section 10)."""

from datetime import date

import psycopg
from psycopg.rows import dict_row

# A row that has not been checked against the official text is never reported as verified.
VERSIONS = """
SELECT v.id, v.reference, v.text, v.valid_from, v.valid_to, v.changed_by, v.verified_at,
       CASE WHEN v.verified_at IS NULL THEN 'unverified' ELSE v.status END AS status,
       d.type || ' ' || d.number || '/' || d.year AS document, d.source_url
FROM provision_versions v
JOIN documents d ON d.id = v.changed_by
WHERE v.reference = %(reference)s
"""
VERSION_ON = (
    VERSIONS + " AND v.valid_from <= %(as_of)s AND (v.valid_to IS NULL OR %(as_of)s < v.valid_to)"
)
MAX_VERSIONS = 10
MAX_RULINGS = 5


def version_on(conn: psycopg.Connection, reference: str, as_of: date) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(VERSION_ON, {"reference": reference, "as_of": as_of}).fetchone()


def versions_of(conn: psycopg.Connection, reference: str) -> list[dict]:
    """The most recent versions of a provision, oldest first."""
    query = VERSIONS + " ORDER BY v.valid_from DESC LIMIT %(limit)s"
    with conn.cursor(row_factory=dict_row) as cursor:
        rows = cursor.execute(query, {"reference": reference, "limit": MAX_VERSIONS}).fetchall()
    return rows[::-1]


def replacements_of(conn: psycopg.Connection, version_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT v.reference FROM provision_replacements r "
        "JOIN provision_versions v ON v.id = r.replacement_version_id "
        "WHERE r.provision_version_id = %s ORDER BY v.reference",
        (version_id,),
    )
    return [row[0] for row in rows]


def rulings_on(conn: psycopg.Connection, reference: str, as_of: date) -> list[dict]:
    """Court rulings on a provision that had been pronounced by the reference date."""
    query = (
        "SELECT r.id, r.ruling_number, r.decided_on, r.reference, r.holding_summary, "
        "d.source_url FROM court_rulings r JOIN documents d ON d.id = r.document_id "
        "WHERE r.reference = %s AND r.decided_on <= %s ORDER BY r.decided_on, r.id LIMIT %s"
    )
    with conn.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(query, (reference, as_of, MAX_RULINGS)).fetchall()
