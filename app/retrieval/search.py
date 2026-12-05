"""Hybrid chunk retrieval: exact article lookup, full text, and vector search."""

from collections.abc import Callable
from datetime import date

import psycopg
from psycopg.rows import dict_row

from app.graph.state import Reference

Embed = Callable[[list[str]], list[list[float]]]

MAX_CHUNKS = 8
# Reciprocal rank fusion constant; exact matches always rank above the others.
RANK_CONSTANT = 60

# Only chunks of versions that apply on the reference date.
CHUNKS = """
SELECT c.id, c.text, c.section_type, v.reference, d.source_url,
       d.type || ' ' || d.number || '/' || d.year AS document
FROM chunks c
JOIN provision_versions v ON v.id = c.provision_version_id
JOIN documents d ON d.id = c.document_id
WHERE v.valid_from <= %(as_of)s AND (v.valid_to IS NULL OR %(as_of)s < v.valid_to)
  AND (cardinality(%(references)s::text[]) = 0 OR v.reference = ANY(%(references)s))
"""
EXACT = (
    CHUNKS
    + """
  AND cardinality(%(references)s::text[]) > 0
ORDER BY v.reference, c.section_type, c.id
LIMIT %(limit)s
"""
)
# plainto_tsquery requires every word; a question needs any of them.
ANY_WORD = "replace(plainto_tsquery('simple', %(question)s)::text, '&', '|')::tsquery"
FULL_TEXT = (
    CHUNKS
    + f"""
  AND c.tsv @@ {ANY_WORD}
ORDER BY ts_rank(c.tsv, {ANY_WORD}) DESC, c.id
LIMIT %(limit)s
"""
)
VECTOR = (
    CHUNKS
    + """
  AND c.embedding IS NOT NULL
ORDER BY c.embedding <=> %(vector)s::vector, c.id
LIMIT %(limit)s
"""
)


def known_references(conn: psycopg.Connection, item: Reference) -> list[str]:
    """Stored references for a named article or paragraph, at any date."""
    prefix = "KUHP " if item.law == "KUHP" else ""
    article = f"{prefix}Pasal {item.article}"
    query = "SELECT DISTINCT reference FROM provision_versions WHERE "
    if item.paragraph:
        exact = f"{article} ayat ({item.paragraph})"
        rows = conn.execute(query + "reference = %s", (exact,)).fetchall()
        # Some articles are stored whole, without separate paragraphs.
        rows = rows or conn.execute(query + "reference = %s", (article,)).fetchall()
    else:
        rows = conn.execute(
            query + "reference = %s OR reference LIKE %s ORDER BY reference",
            (article, f"{article} ayat (%"),
        ).fetchall()
    return [row[0] for row in rows]


def search_chunks(
    conn: psycopg.Connection, question: str, references: list[str], as_of: date, embed: Embed
) -> list[dict]:
    parameters = {
        "question": question,
        "references": references,
        "as_of": as_of,
        "vector": str(embed([question])[0]),
        "limit": MAX_CHUNKS,
    }
    scores: dict[int, float] = {}
    chunks: dict[int, dict] = {}
    with conn.cursor(row_factory=dict_row) as cursor:
        for query, bonus in ((EXACT, 1), (FULL_TEXT, 0), (VECTOR, 0)):
            for rank, row in enumerate(cursor.execute(query, parameters).fetchall()):
                chunks[row["id"]] = row
                scores[row["id"]] = scores.get(row["id"], 0) + bonus + 1 / (RANK_CONSTANT + rank)
    best = sorted(scores, key=lambda i: (-scores[i], i))[:MAX_CHUNKS]
    return [chunks[i] for i in best]
