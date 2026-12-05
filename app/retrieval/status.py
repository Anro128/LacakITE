"""Status lookup by date (prd.md section 10)."""

from datetime import date

import psycopg
from psycopg.rows import dict_row

# A row that has not been checked against the official text is never reported as verified.
VERSION_ON = """
SELECT id, reference, text, valid_from, valid_to, changed_by, verified_at,
       CASE WHEN verified_at IS NULL THEN 'unverified' ELSE status END AS status
FROM provision_versions
WHERE reference = %(reference)s
  AND valid_from <= %(as_of)s
  AND (valid_to IS NULL OR %(as_of)s < valid_to)
"""


def version_on(conn: psycopg.Connection, reference: str, as_of: date) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(VERSION_ON, {"reference": reference, "as_of": as_of}).fetchone()
