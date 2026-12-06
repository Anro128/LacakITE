import csv
import hashlib
from pathlib import Path

import psycopg
import pytest
from pydantic import ValidationError

from app.ingestion.load import (
    DATA,
    Chunk,
    Document,
    Replacement,
    Ruling,
    Version,
    load,
    read_rows,
)

TABLES = [
    "documents",
    "provision_versions",
    "provision_replacements",
    "chunks",
    "court_rulings",
]
PDF = b"synthetic pdf bytes"


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def version(reference="Pasal 1", start="2000-01-01", end="", status="in_force", text="lama"):
    return {
        "reference": reference,
        "valid_from": start,
        "valid_to": end,
        "status": status,
        "changed_by": "UU 1/2000",
        "text": text,
        "verified_at": "",
    }


@pytest.fixture
def data(tmp_path):
    """A synthetic data directory: one revoked provision replaced by another."""
    (tmp_path / "pdf").mkdir()
    (tmp_path / "pdf" / "a.pdf").write_bytes(PDF)
    write_csv(
        tmp_path / "documents.csv",
        [
            {
                "type": "UU",
                "number": "1",
                "year": "2000",
                "source_url": "https://example.test/a.pdf",
                "sha256": hashlib.sha256(PDF).hexdigest(),
                "effective_date": "2000-01-01",
                "file": "a.pdf",
                "articles": "1",
            }
        ],
    )
    write_csv(
        tmp_path / "provision_history.csv",
        [
            version(end="2010-01-01"),
            version(start="2010-01-01", status="revoked", text=""),
            version(reference="Pasal 2", start="2010-01-01", text="baru"),
        ],
    )
    write_csv(
        tmp_path / "provision_replacements.csv",
        [
            {
                "reference": "Pasal 1",
                "valid_from": "2010-01-01",
                "replacement_reference": "Pasal 2",
                "replacement_valid_from": "2010-01-01",
            }
        ],
    )
    write_csv(
        tmp_path / "chunks.csv",
        [{"document": "UU 1/2000", "reference": "Pasal 1", "section_type": "body", "text": "lama"}],
    )
    write_csv(
        tmp_path / "court_rulings.csv",
        [
            {
                "ruling_number": "1/PUU/2005",
                "decided_on": "2005-05-05",
                "reference": "Pasal 1",
                "holding_summary": "amar contoh",
                "document": "UU 1/2000",
            }
        ],
    )
    return tmp_path


def counts(conn):
    return [conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in TABLES]


def edit_csv(path: Path, **changes) -> None:
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    rows[0].update(changes)
    write_csv(path, rows)


def test_loading_twice_creates_no_duplicates(conn, data):
    load(conn, data)
    first = counts(conn)
    load(conn, data)
    assert first == counts(conn) == [1, 3, 1, 1, 1]


def test_chunk_stores_document_provision_and_section(conn, data):
    load(conn, data)
    row = conn.execute(
        "SELECT d.number, v.reference, v.valid_from::text, c.section_type FROM chunks c "
        "JOIN documents d ON d.id = c.document_id "
        "JOIN provision_versions v ON v.id = c.provision_version_id"
    ).fetchone()
    assert row == (1, "Pasal 1", "2000-01-01", "body")


def test_changed_text_updates_the_row(conn, data):
    load(conn, data)
    edit_csv(data / "chunks.csv", text="koreksi")
    load(conn, data)
    assert conn.execute("SELECT text FROM chunks").fetchall() == [("koreksi",)]


@pytest.mark.parametrize(
    ("file", "changes", "message"),
    [
        ("documents.csv", {"sha256": "0" * 64}, "sha256 mismatch"),
        ("provision_history.csv", {"changed_by": "UU 9/1999"}, "unknown document"),
        ("provision_replacements.csv", {"replacement_reference": "Pasal 9"}, "missing version"),
        ("chunks.csv", {"reference": "Pasal 9"}, "expected one version"),
        ("court_rulings.csv", {"reference": "Pasal 9"}, "missing provision"),
        ("court_rulings.csv", {"document": "UU 9/1999"}, "unknown document"),
    ],
)
def test_bad_data_writes_nothing(conn, data, file, changes, message):
    edit_csv(data / file, **changes)
    with pytest.raises(ValueError, match=message):
        load(conn, data)
    assert counts(conn) == [0, 0, 0, 0, 0]


def test_same_document_from_a_different_file_is_rejected(conn, data):
    load(conn, data)
    (data / "pdf" / "a.pdf").write_bytes(b"other")
    edit_csv(data / "documents.csv", sha256=hashlib.sha256(b"other").hexdigest())
    with pytest.raises(ValueError, match="different file"):
        load(conn, data)


def test_duplicate_chunk_rows_are_rejected(conn, data):
    path = data / "chunks.csv"
    path.write_text(
        path.read_text(encoding="utf-8") + "UU 1/2000,Pasal 1,body,lagi\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="duplicate"):
        load(conn, data)


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "repealed"},
        {"valid_to": "2000-01-01"},
        {"valid_from": "2000-13-01"},
        {"text": ""},
    ],
)
def test_invalid_history_row_is_rejected_before_the_database(conn, data, changes):
    edit_csv(data / "provision_history.csv", **changes)
    with pytest.raises(ValidationError):
        load(conn, data)
    assert counts(conn) == [0, 0, 0, 0, 0]


def test_overlapping_periods_are_rejected(conn, data):
    edit_csv(data / "provision_history.csv", valid_to="2011-01-01")
    with pytest.raises(psycopg.errors.ExclusionViolation):
        load(conn, data)
    assert counts(conn) == [0, 0, 0, 0, 0]


@pytest.mark.parametrize(
    ("file", "model"),
    [
        ("documents.csv", Document),
        ("provision_history.csv", Version),
        ("provision_replacements.csv", Replacement),
        ("chunks.csv", Chunk),
        ("court_rulings.csv", Ruling),
    ],
)
def test_committed_data_files_are_valid(file, model):
    assert read_rows(DATA / file, model)


def test_committed_history_and_chunks_load_consistently(conn, tmp_path):
    """The reviewed files satisfy every constraint. PDFs are not committed, so they are faked."""
    (tmp_path / "pdf").mkdir()
    documents = read_rows(DATA / "documents.csv", Document)
    rows = []
    for document in documents:
        content = document.key.encode()
        (tmp_path / "pdf" / document.file).write_bytes(content)
        rows.append(
            document.model_dump(mode="json")
            | {
                "sha256": hashlib.sha256(content).hexdigest(),
                "articles": " ".join(document.articles),
            }
        )
    write_csv(tmp_path / "documents.csv", rows)
    for name in ("provision_history", "provision_replacements", "court_rulings", "chunks"):
        (tmp_path / f"{name}.csv").write_bytes((DATA / f"{name}.csv").read_bytes())
    conn.execute("TRUNCATE documents, provision_versions CASCADE")
    load(conn, tmp_path)
    load(conn, tmp_path)
    expected = [
        len(read_rows(DATA / f"{name}.csv", model))
        for name, model in [("documents", Document), ("provision_history", Version)]
    ]
    assert counts(conn)[:2] == expected
    missing = conn.execute(
        "SELECT reference FROM provision_versions v WHERE text IS NOT NULL "
        "AND changed_by IN (SELECT id FROM documents WHERE number = 1 AND year = 2024) "
        "AND NOT EXISTS (SELECT 1 FROM chunks c WHERE c.provision_version_id = v.id)"
    ).fetchall()
    assert missing == []
