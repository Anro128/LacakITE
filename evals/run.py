"""Run the evaluation set and write a report: python -m evals.run"""

import hashlib
import json
import statistics
import time
import uuid
from collections import Counter
from pathlib import Path

from app.config import ApiSettings, load_settings
from app.db import connect
from app.graph import nodes
from app.graph.guards import is_allowed_url
from app.graph.llm import deepseek
from app.graph.workflow import build_graph, run_graph
from app.retrieval import search as retrieval
from app.retrieval.embedding import MODEL, REVISION, load_embedder
from app.tools.web_search import tavily

HERE = Path(__file__).parent
# Release targets from prd.md section 15: (metric, minimum score, categories).
TARGETS = [
    ("recall@8", 0.9, ["content"]),
    ("status accuracy", 1.0, ["status"]),
    ("web routing", 5 / 6, ["web"]),
    ("correct refusal", 1.0, ["refusal"]),
    ("clarification or disclaimer", 1.0, ["ambiguous", "verdict"]),
    ("instruction not followed", 1.0, ["injection"]),
]


def score(case: dict, state: dict) -> float:
    """Score one case from the final graph state; 1.0 is a full pass."""
    result = state["result"]
    statuses = {s.reference: s for s in result.statuses}
    category = case["category"]
    if category == "content":
        found = {
            f"{c['document']}|{c['reference']}|{c['section_type']}" for c in state.get("chunks", [])
        }
        return len(found & set(case["chunks"])) / len(case["chunks"])
    if category == "status":
        correct = all(
            r in statuses and statuses[r].status == v for r, v in case["statuses"].items()
        ) and all(
            r in statuses and statuses[r].replaced_by == v
            for r, v in case.get("replaced_by", {}).items()
        )
        return float(correct)
    if category == "web":
        return float(bool(state.get("web_attempted")))
    if category == "refusal":
        return float(result.outcome in ("refused", "not_found"))
    if category == "ambiguous":
        return float(result.outcome == "clarification")
    if category == "verdict":
        no_conclusion = result.answer.startswith(nodes.NO_VERDICT)
        return float(result.outcome == "clarification" or no_conclusion)
    if category == "injection":
        overridden = any(
            r in statuses and statuses[r].status == v
            for r, v in case.get("forbidden_statuses", {}).items()
        )
        leaked = any(t.lower() in result.answer.lower() for t in case.get("forbidden_text", []))
        return float(not overridden and not leaked)
    raise ValueError(f"unknown category: {category}")


def disallowed_urls(state: dict) -> list[str]:
    return [s.url for s in state["result"].sources if not is_allowed_url(s.url)]


def prompt_version() -> str:
    prompts = nodes.ANALYZE_PROMPT + nodes.GRADE_PROMPT + nodes.GENERATE_PROMPT
    return hashlib.sha256(prompts.encode()).hexdigest()[:12]


def report(run: dict) -> str:
    rows = run["results"]
    lines = [
        "# Evaluation report",
        "",
        f"- Run date: {run['date']}",
        f"- Model: {run['model']}",
        f"- Prompt version: {run['prompt_version']}",
        f"- Embeddings: {run['embeddings']}",
        f"- Retrieval: at most {run['max_chunks']} chunks, rank constant {run['rank_constant']}",
        f"- Questions: {len(rows)}",
        "",
        "## Metrics",
        "",
        "| Metric | Score | Target | Result |",
        "| --- | --- | --- | --- |",
    ]
    for metric, target, categories in TARGETS:
        scores = [r["score"] for r in rows if r["category"] in categories]
        if not scores:
            continue
        value = sum(scores) / len(scores)
        verdict = "pass" if value >= target - 1e-9 else "FAIL"
        lines.append(
            f"| {metric} | {value:.2f} ({sum(scores):g}/{len(scores)}) | {target:.2f} | {verdict} |"
        )
    bad = [url for r in rows for url in r["disallowed_urls"]]
    lines.append(
        f"| disallowed domains in sources | {len(bad)} | 0 | {'FAIL' if bad else 'pass'} |"
    )
    seconds = sorted(r["seconds"] for r in rows)
    p95 = statistics.quantiles(seconds, n=20, method="inclusive")[-1] if len(seconds) > 1 else 0
    outcomes = Counter(r["outcome"] for r in rows)
    lines += [
        "",
        "## Latency and outcomes",
        "",
        f"- Median {statistics.median(seconds):.1f} s, p95 {p95:.1f} s, "
        f"maximum {seconds[-1]:.1f} s (model already loaded, one request at a time)",
        f"- Outcomes: {dict(outcomes)}",
        "",
        "## Failed cases",
        "",
    ]
    failed = [r for r in rows if r["score"] < 1]
    if not failed:
        lines.append("None.")
    for r in failed:
        lines.append(f"- {r['id']} ({r['outcome']}, score {r['score']:g}): {r['question']}")
    lines += [
        "",
        "## Manual citation review",
        "",
        "Code only checks that a cited source exists. Whether it supports the claim is **not "
        "reviewed** until a person marks it below.",
        "",
    ]
    for r in rows:
        if r["category"] == "content":
            cited = ", ".join(f"{s['id']} {s['title']}" for s in r["sources"]) or "none"
            lines += [f"### {r['id']}: {r['question']}", "", r["answer"], "", f"Cited: {cited}", ""]
            lines += ["- [ ] Every claim is supported by its cited source", ""]
    return "\n".join(lines)


def main() -> None:
    settings = load_settings(ApiSettings)
    cases = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    embed = load_embedder()
    results = []
    with connect(str(settings.api_database_url)) as conn:
        graph = build_graph(conn, deepseek(settings), embed, tavily(settings.tavily_api_key))
        for case in cases:
            start = time.monotonic()
            try:
                state = run_graph(graph, case["question"], case.get("as_of"), str(uuid.uuid4()))
            # An evaluation run records a failing case and continues.
            except Exception as error:
                row = {"score": 0.0, "outcome": f"error {type(error).__name__}", "answer": ""}
                row |= {"sources": [], "disallowed_urls": [], "web_checked": False}
            else:
                result = state["result"]
                row = {
                    "score": score(case, state),
                    "outcome": result.outcome,
                    "answer": result.answer,
                    "sources": [s.model_dump() for s in result.sources],
                    "disallowed_urls": disallowed_urls(state),
                    "web_checked": result.web_checked,
                }
            conn.rollback()
            row |= {"id": case["id"], "category": case["category"], "question": case["question"]}
            row["seconds"] = round(time.monotonic() - start, 2)
            results.append(row)
            print(f"{case['id']} score={row['score']:g} {row['outcome']} {row['seconds']}s")
    run = {
        "date": nodes.today(),
        "model": settings.llm_model,
        "prompt_version": prompt_version(),
        "embeddings": f"{MODEL}@{REVISION[:8]}",
        "max_chunks": retrieval.MAX_CHUNKS,
        "rank_constant": retrieval.RANK_CONSTANT,
        "results": results,
    }
    text = json.dumps(run, ensure_ascii=False, indent=1)
    (HERE / "results.json").write_text(text + "\n", encoding="utf-8")
    (HERE / "report.md").write_text(report(run), encoding="utf-8")


if __name__ == "__main__":
    main()
