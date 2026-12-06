import uuid
from datetime import date

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api.main import MAX_TRACKED_CLIENTS, RateLimiter, create_app
from app.api.schemas import Answer
from app.graph.guards import GuardFailure, InvalidInput
from app.graph.llm import DependencyUnavailable


def answer(question, as_of, request_id):
    return Answer(
        request_id=request_id,
        outcome="answered",
        answer="jawaban",
        as_of=as_of or date(2026, 1, 1),
        statuses=[],
        sources=[],
        web_checked=False,
        disclaimer="Bukan nasihat hukum.",
    )


def failing(error):
    def raise_error(*args):
        raise error

    return raise_error


def client(answerer=answer, limiter=None):
    return TestClient(create_app(answerer, limiter))


def test_success():
    response = client().post("/v1/questions", json={"question": "apa?", "as_of": "2020-05-01"})
    assert response.status_code == 200
    body = response.json()
    assert body["as_of"] == "2020-05-01" and body["outcome"] == "answered"
    assert uuid.UUID(body["request_id"])


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"question": ""},
        {"question": "a" * 1001},
        {"question": "rahasia", "as_of": "2020-13-01"},
        {"question": "rahasia", "extra": 1},
        {"question": 5},
        {"question": "a" * 20000},
    ],
)
def test_invalid_input_is_422_without_echo(body):
    response = client(failing(AssertionError("must not run"))).post("/v1/questions", json=body)
    assert response.status_code == 422
    assert set(response.json()) == {"message", "request_id"}
    assert "rahasia" not in response.text


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (InvalidInput("x"), 422),
        (DependencyUnavailable("rahasia"), 503),
        (psycopg.OperationalError("rahasia"), 503),
        (GuardFailure("rahasia"), 500),
        (KeyError("rahasia"), 500),
    ],
)
def test_failures_give_a_generic_body(error, status, caplog):
    response = client(failing(error)).post("/v1/questions", json={"question": "pertanyaanku"})
    assert response.status_code == status
    assert set(response.json()) == {"message", "request_id"}
    assert "rahasia" not in response.text
    assert "pertanyaanku" not in caplog.text and "rahasia" not in caplog.text


def test_rate_limit():
    api = client(limiter=RateLimiter(limit=2))
    codes = [api.post("/v1/questions", json={"question": "apa?"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_rate_limit_window_and_client_cap():
    limiter = RateLimiter(limit=1, window=10)
    assert limiter.allow("a", 0) and not limiter.allow("a", 5) and limiter.allow("a", 10)
    for number in range(MAX_TRACKED_CLIENTS):
        limiter.allow(str(number), 100)
    assert not limiter.allow("new", 101)
    assert limiter.allow("new", 200)
    assert len(limiter.hits) <= MAX_TRACKED_CLIENTS


@pytest.mark.parametrize("path", ["/", "/app.js", "/style.css"])
def test_ui_is_served_with_a_content_security_policy(path):
    response = client().get(path)
    assert response.status_code == 200
    assert "default-src 'self'" in response.headers["content-security-policy"]


def test_ui_works_under_the_content_security_policy():
    # The policy allows only same-origin files, so inline styles and scripts would be blocked.
    page = client().get("/").text
    assert 'style="' not in page and "<style" not in page
    assert all(tag.count("src=") for tag in page.split("<script")[1:])
    assert 'rel="stylesheet"' in page and "https://" not in page.replace("http://", "")


def test_ui_shows_numbers_instead_of_source_codes():
    script = client().get("/app.js").text
    # Source ids are used as keys only; what the reader sees is the running number.
    assert "numberSources" in script and "numbers[s.id]" in script
    assert "`[${s.id}]`" not in script


def test_ui_never_interprets_server_text_as_html():
    script = client().get("/app.js").text
    assert "innerHTML" not in script and "textContent" in script
