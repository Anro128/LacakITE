from datetime import date

import pytest

from app.retrieval.status import version_on

REFERENCE = "Pasal 1 ayat (1)"


@pytest.fixture
def history(conn):
    """Synthetic data: two consecutive versions, the second one open ended."""
    document = conn.execute(
        "INSERT INTO documents (type, number, year, source_url, sha256, effective_date) "
        "VALUES ('UU', 1, 2000, 'https://example.test', %s, '2000-01-01') RETURNING id",
        ("a" * 64,),
    ).fetchone()[0]
    for text, start, end, status in [
        ("lama", "2000-01-01", "2010-06-15", "in_force"),
        ("baru", "2010-06-15", None, "amended"),
    ]:
        conn.execute(
            "INSERT INTO provision_versions "
            "(reference, text, valid_from, valid_to, status, changed_by, verified_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, '2020-01-01')",
            (REFERENCE, text, start, end, status, document),
        )
    return conn


@pytest.mark.parametrize(
    ("as_of", "expected"),
    [
        (date(1999, 12, 31), None),
        (date(2000, 1, 1), "lama"),
        (date(2010, 6, 14), "lama"),
        (date(2010, 6, 15), "baru"),
        (date(2100, 1, 1), "baru"),
    ],
)
def test_date_boundaries(history, as_of, expected):
    version = version_on(history, REFERENCE, as_of)
    assert (version and version["text"]) == expected


def test_closed_last_version_ends_on_valid_to(history):
    history.execute("UPDATE provision_versions SET valid_to = '2020-01-01' WHERE text = 'baru'")
    assert version_on(history, REFERENCE, date(2019, 12, 31))["text"] == "baru"
    assert version_on(history, REFERENCE, date(2020, 1, 1)) is None


def test_unknown_reference(history):
    assert version_on(history, "Pasal 99", date(2005, 1, 1)) is None


def test_unchecked_row_is_reported_as_unverified(history):
    assert version_on(history, REFERENCE, date(2005, 1, 1))["status"] == "in_force"
    history.execute("UPDATE provision_versions SET verified_at = NULL")
    assert version_on(history, REFERENCE, date(2005, 1, 1))["status"] == "unverified"
