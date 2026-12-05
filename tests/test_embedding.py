import os
import sys
from types import SimpleNamespace

from app.retrieval.embedding import MODEL, REVISION, load_embedder


def test_model_is_pinned_and_background_conversion_is_disabled(monkeypatch):
    loaded = {}

    def fake_model(name, revision):
        loaded.update(
            name=name,
            revision=revision,
            conversion_disabled=os.environ.get("DISABLE_SAFETENSORS_CONVERSION"),
        )

    monkeypatch.delenv("DISABLE_SAFETENSORS_CONVERSION", raising=False)
    monkeypatch.setitem(
        sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=fake_model)
    )
    load_embedder()
    assert loaded == {"name": MODEL, "revision": REVISION, "conversion_disabled": "1"}
