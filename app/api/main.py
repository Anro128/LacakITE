"""HTTP API and static UI.

Run: uvicorn app.api.main:production --factory
"""

import logging
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from datetime import date
from pathlib import Path

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.schemas import Answer, Question
from app.config import ApiSettings, load_settings
from app.db import connect
from app.graph.guards import MAX_QUESTION_LENGTH, GuardFailure, InvalidInput, log_decision
from app.graph.llm import DependencyUnavailable, deepseek
from app.graph.workflow import answer_question, build_graph
from app.retrieval.embedding import load_embedder
from app.tools.web_search import tavily

STATIC = Path(__file__).parent / "static"
RATE_LIMIT = 10
RATE_WINDOW_SECONDS = 60
MAX_TRACKED_CLIENTS = 1000
MAX_BODY_BYTES = 8 * MAX_QUESTION_LENGTH
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
MESSAGES = {
    422: "Input tidak valid.",
    429: "Terlalu banyak permintaan. Coba lagi sebentar.",
    500: "Terjadi kesalahan pada server.",
    503: "Layanan pendukung tidak tersedia. Coba lagi nanti.",
}

logger = logging.getLogger("api")

# (question, reference date, request id) -> answer
Answerer = Callable[[str, date | None, str], Answer]


class RateLimiter:
    """Sliding window per client, in memory: enough for a single local process."""

    def __init__(self, limit: int = RATE_LIMIT, window: float = RATE_WINDOW_SECONDS) -> None:
        self.limit, self.window = limit, window
        self.hits: dict[str, deque[float]] = {}
        self.lock = threading.Lock()

    def allow(self, client: str, now: float) -> bool:
        with self.lock:
            if len(self.hits) >= MAX_TRACKED_CLIENTS and client not in self.hits:
                self.hits = {k: v for k, v in self.hits.items() if now - v[-1] < self.window}
                if len(self.hits) >= MAX_TRACKED_CLIENTS:
                    return False
            hits = self.hits.setdefault(client, deque())
            while hits and now - hits[0] >= self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True


def error_response(status: int, request_id: str) -> JSONResponse:
    # Never echo input or internal detail.
    return JSONResponse(
        {"message": MESSAGES[status], "request_id": request_id},
        status_code=status,
        headers=SECURITY_HEADERS,
    )


def create_app(answer: Answerer, limiter: RateLimiter | None = None) -> FastAPI:
    limiter = limiter or RateLimiter()
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @api.middleware("http")
    async def limit_and_secure(request: Request, call_next):
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isdigit() or int(length) > MAX_BODY_BYTES:
                return error_response(422, str(uuid.uuid4()))
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    @api.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
        return error_response(422, str(uuid.uuid4()))

    @api.post("/v1/questions")
    def questions(body: Question, request: Request) -> Answer:
        request_id = str(uuid.uuid4())
        client = request.client.host if request.client else "unknown"
        if not limiter.allow(client, time.monotonic()):
            log_decision(request_id, "rate_limit", "exceeded")
            return error_response(429, request_id)
        try:
            return answer(body.question, body.as_of, request_id)
        except InvalidInput:
            return error_response(422, request_id)
        except (DependencyUnavailable, psycopg.Error) as error:
            logger.error("request_id=%s error=%s", request_id, type(error).__name__)
            return error_response(503, request_id)
        except GuardFailure:
            return error_response(500, request_id)
        # The last boundary: every failure gets a generic body with the request ID.
        except Exception as error:
            logger.error("request_id=%s error=%s", request_id, type(error).__name__)
            return error_response(500, request_id)

    api.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
    return api


def production() -> FastAPI:
    """Validate configuration and load the model once, before the first request."""
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("guard").setLevel(logging.INFO)
    settings = load_settings(ApiSettings)
    complete = deepseek(settings)
    search = tavily(settings.tavily_api_key)
    embed = load_embedder()

    def answer(question: str, as_of: date | None, request_id: str) -> Answer:
        # The API role can only read.
        with connect(str(settings.api_database_url)) as conn:
            graph = build_graph(conn, complete, embed, search)
            return answer_question(graph, question, as_of, request_id)

    return create_app(answer)
