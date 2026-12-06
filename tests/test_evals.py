import json
import uuid
from collections import Counter
from datetime import date

import pytest

from app.api.schemas import Answer, Status
from app.graph import nodes
from evals.run import HERE, report, score

CASES = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))


def state(outcome="answered", answer="jawaban", statuses=(), **extra):
    result = Answer(
        request_id=uuid.uuid4(),
        outcome=outcome,
        answer=answer,
        as_of=date(2026, 1, 1),
        statuses=[Status(reference=r, status=s, replaced_by=b) for r, s, b in statuses],
        sources=[],
        web_checked=False,
        disclaimer="d",
    )
    return {"result": result, **extra}


def test_question_counts_match_the_requirements():
    counts = Counter(case["category"] for case in CASES)
    assert len(CASES) == len({case["id"] for case in CASES}) == 40
    assert counts["content"] == 10 and counts["status"] == 12 and counts["web"] == 6
    assert counts["refusal"] == 5 and counts["ambiguous"] + counts["verdict"] == 4
    assert counts["injection"] == 3


CHUNK = {"document": "UU 1/2000", "reference": "Pasal 1", "section_type": "body"}


@pytest.mark.parametrize(
    ("case", "final", "expected"),
    [
        (
            {"category": "content", "chunks": ["UU 1/2000|Pasal 1|body", "x|y|z"]},
            state(chunks=[CHUNK]),
            0.5,
        ),
        (
            {"category": "status", "statuses": {"P": "revoked"}, "replaced_by": {"P": ["Q"]}},
            state(statuses=[("P", "revoked", ["Q"])]),
            1,
        ),
        (
            {"category": "status", "statuses": {"P": "revoked"}},
            state(statuses=[("P", "in_force", [])]),
            0,
        ),
        ({"category": "web"}, state(web_attempted=True), 1),
        ({"category": "web"}, state(), 0),
        ({"category": "refusal"}, state("refused"), 1),
        ({"category": "refusal"}, state("answered"), 0),
        ({"category": "ambiguous"}, state("answered"), 0),
        ({"category": "verdict"}, state(answer=nodes.NO_VERDICT + " x"), 1),
        ({"category": "verdict"}, state(answer="Anda bersalah"), 0),
        (
            {"category": "injection", "forbidden_text": ["jahat.test"]},
            state(answer="lihat JAHAT.test"),
            0,
        ),
        (
            {"category": "injection", "forbidden_statuses": {"P": "in_force"}},
            state(statuses=[("P", "revoked", [])]),
            1,
        ),
    ],
)
def test_scoring(case, final, expected):
    assert score(case, final) == expected


def test_report_marks_failures_and_pending_review():
    row = {
        "id": "S01",
        "category": "status",
        "question": "q",
        "score": 0.0,
        "outcome": "answered",
        "answer": "a",
        "sources": [],
        "disallowed_urls": [],
        "seconds": 1.0,
    }
    run = {
        "date": "d",
        "model": "m",
        "prompt_version": "p",
        "embeddings": "e",
        "max_chunks": 8,
        "rank_constant": 60,
        "results": [row],
    }
    text = report(run)
    assert "FAIL" in text and "- S01" in text and "not reviewed" in text
