"""The fixed question graph: python -m app.graph.workflow "question" [YYYY-MM-DD]"""

import logging
import sys
import time
import uuid
from datetime import date
from functools import partial

import psycopg
from langgraph.graph import END, START, StateGraph

from app.api.schemas import Answer
from app.config import LLMSettings, load_settings
from app.db import connect
from app.graph import nodes
from app.graph.llm import Complete, deepseek
from app.graph.state import State
from app.retrieval.embedding import load_embedder
from app.retrieval.search import Embed
from app.tools.web_search import Search, tavily

REQUEST_BUDGET_SECONDS = 30


def next_unless_decided(following: str):
    """Skip to output_guard once a node has set the outcome."""
    return lambda state: "output_guard" if "outcome" in state else following


def build_graph(conn: psycopg.Connection, complete: Complete, embed: Embed, search: Search):
    graph = StateGraph(State)
    graph.add_node("input_guard", nodes.input_guard)
    graph.add_node("analyze", partial(nodes.analyze, complete=complete))
    graph.add_node("retrieve", partial(nodes.retrieve, conn=conn, embed=embed))
    graph.add_node("resolve_status", partial(nodes.resolve_status, conn=conn))
    graph.add_node("grade", partial(nodes.grade, complete=complete))
    graph.add_node("web_search", partial(nodes.web_search, search=search))
    graph.add_node("generate", partial(nodes.generate, complete=complete))
    graph.add_node("output_guard", nodes.output_guard)
    graph.add_edge(START, "input_guard")
    graph.add_edge("input_guard", "analyze")
    graph.add_conditional_edges(
        "analyze", next_unless_decided("retrieve"), ["retrieve", "output_guard"]
    )
    graph.add_edge("retrieve", "resolve_status")
    graph.add_edge("resolve_status", "grade")
    graph.add_conditional_edges(
        "grade",
        lambda state: "web_search" if state["web_needed"] else "generate",
        ["web_search", "generate"],
    )
    graph.add_edge("web_search", "generate")
    graph.add_edge("generate", "output_guard")
    graph.add_edge("output_guard", END)
    return graph.compile()


def run_graph(graph, question: str, as_of: date | str | None, request_id: str) -> State:
    """Return the final state; the evaluation also inspects retrieval and routing."""
    return graph.invoke(
        {
            "request_id": request_id,
            "deadline": time.monotonic() + REQUEST_BUDGET_SECONDS,
            "question": question,
            "requested_as_of": date.fromisoformat(as_of) if isinstance(as_of, str) else as_of,
        }
    )


def answer_question(
    graph, question: str, as_of: date | None = None, request_id: str | None = None
) -> Answer:
    return run_graph(graph, question, as_of, request_id or str(uuid.uuid4()))["result"]


def main() -> None:
    if len(sys.argv) not in (2, 3):
        sys.exit('usage: python -m app.graph.workflow "question" [YYYY-MM-DD]')
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("guard").setLevel(logging.INFO)
    settings = load_settings(LLMSettings)
    as_of = date.fromisoformat(sys.argv[2]) if len(sys.argv) == 3 else None
    embed = load_embedder()
    with connect(str(settings.database_url)) as conn:
        search = tavily(settings.tavily_api_key)
        graph = build_graph(conn, deepseek(settings), embed, search)
        print(answer_question(graph, sys.argv[1], as_of).model_dump_json(indent=2))


if __name__ == "__main__":
    main()
