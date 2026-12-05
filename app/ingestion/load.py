"""Validate the reviewed CSV files and load them idempotently: python -m app.ingestion.load"""

import csv
import hashlib
from datetime import date
from pathlib import Path
from typing import Literal, TypeVar

import psycopg
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

from app.config import load_settings
from app.db import connect
from app.retrieval.embedding import embed_missing, load_embedder

DATA = Path(__file__).resolve().parents[2] / "data"
RowType = TypeVar("RowType", bound="Row")


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @model_validator(mode="before")
    @classmethod
    def empty_cells_are_missing(cls, values: dict) -> dict:
        return {key: value for key, value in values.items() if value != ""}


class Document(Row):
    type: str
    number: int = Field(gt=0)
    year: int = Field(ge=1945)
    source_url: HttpUrl
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    effective_date: date
    file: str = Field(pattern=r"^[A-Za-z0-9_-]+\.pdf$")
    # Space separated article numbers whose text is chunked from this document.
    articles: list[str] = []

    @field_validator("articles", mode="before")
    @classmethod
    def split_articles(cls, value: str) -> list[str]:
        return value.split()

    @property
    def key(self) -> str:
        return f"{self.type} {self.number}/{self.year}"


class Version(Row):
    reference: str
    valid_from: date
    valid_to: date | None = None
    status: Literal["in_force", "amended", "revoked", "unverified"]
    changed_by: str
    text: str | None = None
    verified_at: date | None = None

    @model_validator(mode="after")
    def check_period_and_text(self) -> "Version":
        if self.valid_to and self.valid_to <= self.valid_from:
            raise ValueError("valid_to must be after valid_from")
        if self.text is None and self.status in ("in_force", "amended"):
            raise ValueError(f"text is required for status {self.status}")
        return self


class Replacement(Row):
    reference: str
    valid_from: date
    replacement_reference: str
    replacement_valid_from: date


class Chunk(Row):
    document: str
    reference: str
    section_type: Literal["body", "elucidation"]
    text: str


class Ruling(Row):
    ruling_number: str
    decided_on: date
    reference: str
    holding_summary: str
    document: str


def read_rows(path: Path, model: type[RowType]) -> list[RowType]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return [model.model_validate(row) for row in csv.DictReader(file)]


def check_hash(path: Path, expected: str) -> None:
    with path.open("rb") as file:
        actual = hashlib.file_digest(file, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"sha256 mismatch for {path.name}")


def upsert_document(conn: psycopg.Connection, document: Document) -> int:
    existing = conn.execute(
        "SELECT sha256 FROM documents WHERE type = %s AND number = %s AND year = %s",
        (document.type, document.number, document.year),
    ).fetchone()
    if existing and existing[0] != document.sha256:
        raise ValueError(f"{document.key} is already loaded from a different file")
    return conn.execute(
        """
        INSERT INTO documents (type, number, year, source_url, sha256, effective_date)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (type, number, year) DO UPDATE
        SET source_url = EXCLUDED.source_url, effective_date = EXCLUDED.effective_date
        RETURNING id
        """,
        (
            document.type,
            document.number,
            document.year,
            str(document.source_url),
            document.sha256,
            document.effective_date,
        ),
    ).fetchone()[0]


def upsert_version(conn: psycopg.Connection, version: Version, document_id: int) -> int:
    return conn.execute(
        """
        INSERT INTO provision_versions
            (reference, text, valid_from, valid_to, status, changed_by, verified_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (reference, valid_from) DO UPDATE
        SET text = EXCLUDED.text, valid_to = EXCLUDED.valid_to, status = EXCLUDED.status,
            changed_by = EXCLUDED.changed_by, verified_at = EXCLUDED.verified_at
        RETURNING id
        """,
        (
            version.reference,
            version.text,
            version.valid_from,
            version.valid_to,
            version.status,
            document_id,
            version.verified_at,
        ),
    ).fetchone()[0]


def load(conn: psycopg.Connection, data: Path) -> None:
    """Load everything in one transaction. Rows removed from a CSV are not deleted."""
    documents = read_rows(data / "documents.csv", Document)
    versions = read_rows(data / "provision_history.csv", Version)
    replacements = read_rows(data / "provision_replacements.csv", Replacement)
    chunks = read_rows(data / "chunks.csv", Chunk)
    rulings = read_rows(data / "court_rulings.csv", Ruling)
    for document in documents:
        check_hash(data / "pdf" / document.file, document.sha256)
    keys = [(c.document, c.reference, c.section_type) for c in chunks]
    if len(keys) != len(set(keys)):
        raise ValueError("chunks.csv has duplicate rows for one document, reference, and section")

    with conn.transaction():
        document_ids = {d.key: upsert_document(conn, d) for d in documents}

        version_ids = {}
        # Chunks attach to the version with text that their own document created.
        chunk_targets: dict[tuple[str, str], list[int]] = {}
        for version in sorted(versions, key=lambda v: (v.reference, v.valid_from)):
            if version.changed_by not in document_ids:
                raise ValueError(f"unknown document in history: {version.changed_by}")
            version_id = upsert_version(conn, version, document_ids[version.changed_by])
            version_ids[version.reference, version.valid_from] = version_id
            if version.text is not None:
                key = version.changed_by, version.reference
                chunk_targets.setdefault(key, []).append(version_id)

        for link in replacements:
            old = version_ids.get((link.reference, link.valid_from))
            new = version_ids.get((link.replacement_reference, link.replacement_valid_from))
            if old is None or new is None:
                raise ValueError(f"replacement points to a missing version: {link.reference}")
            conn.execute(
                "INSERT INTO provision_replacements VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (old, new),
            )

        for chunk in chunks:
            targets = chunk_targets.get((chunk.document, chunk.reference), [])
            if len(targets) != 1:
                raise ValueError(
                    f"expected one version for {chunk.reference} from {chunk.document}, "
                    f"found {len(targets)}"
                )
            conn.execute(
                """
                INSERT INTO chunks (document_id, provision_version_id, section_type, text)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (document_id, provision_version_id, section_type)
                DO UPDATE SET text = EXCLUDED.text, embedding = NULL
                WHERE chunks.text <> EXCLUDED.text
                """,
                (document_ids[chunk.document], targets[0], chunk.section_type, chunk.text),
            )

        for ruling in rulings:
            if ruling.document not in document_ids:
                raise ValueError(f"unknown document in rulings: {ruling.document}")
            if not any(version.reference == ruling.reference for version in versions):
                raise ValueError(f"ruling points to a missing provision: {ruling.reference}")
            conn.execute(
                """
                INSERT INTO court_rulings
                    (ruling_number, decided_on, reference, holding_summary, document_id)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (ruling_number, reference) DO UPDATE
                SET decided_on = EXCLUDED.decided_on,
                    holding_summary = EXCLUDED.holding_summary,
                    document_id = EXCLUDED.document_id
                """,
                (
                    ruling.ruling_number,
                    ruling.decided_on,
                    ruling.reference,
                    ruling.holding_summary,
                    document_ids[ruling.document],
                ),
            )


def main() -> None:
    with connect(str(load_settings().database_url)) as conn:
        load(conn, DATA)
        print("embedded", embed_missing(conn, load_embedder()))
        for table in (
            "documents",
            "provision_versions",
            "provision_replacements",
            "court_rulings",
            "chunks",
        ):
            query = psycopg.sql.SQL("SELECT count(*) FROM {}").format(psycopg.sql.Identifier(table))
            print(table, conn.execute(query).fetchone()[0])


if __name__ == "__main__":
    main()
