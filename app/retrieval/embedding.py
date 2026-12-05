"""BAAI/bge-m3 embeddings, stored in chunks.embedding."""

import os

import psycopg

from app.retrieval.search import Embed

MODEL = "BAAI/bge-m3"
REVISION = "5617a9f61b028005a4858fdac845db406aefb181"


def load_embedder() -> Embed:
    """Load the model once; the first run downloads it."""
    # The pinned revision has no safetensors file, so transformers would otherwise download an
    # unpinned 2.3 GB conversion in a background thread that delays process exit.
    os.environ["DISABLE_SAFETENSORS_CONVERSION"] = "1"
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(MODEL, revision=REVISION)

    def embed(texts: list[str]) -> list[list[float]]:
        return model.encode(texts, normalize_embeddings=True).tolist()

    return embed


def embed_missing(conn: psycopg.Connection, embed: Embed) -> int:
    """Embed chunks that have no vector yet (new or changed text)."""
    with conn.transaction():
        rows = conn.execute(
            "SELECT id, text FROM chunks WHERE embedding IS NULL ORDER BY id"
        ).fetchall()
        if rows:
            vectors = embed([text for _, text in rows])
            for (chunk_id, _), vector in zip(rows, vectors, strict=True):
                conn.execute(
                    "UPDATE chunks SET embedding = %s::vector WHERE id = %s",
                    (str(vector), chunk_id),
                )
    return len(rows)
