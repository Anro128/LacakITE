import io
import json
import time
import urllib.request

import pytest
from pydantic import BaseModel

from app.config import LLMSettings
from app.graph.llm import DependencyUnavailable, ask, deepseek


class Shape(BaseModel):
    value: int


def replies(*items):
    queue = list(items)
    timeouts = []

    def complete(system, user, timeout):
        timeouts.append(timeout)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    return complete, timeouts


def later():
    return time.monotonic() + 30


def test_invalid_output_is_retried_once():
    complete, timeouts = replies("nonsense", '{"value": 2}')
    assert ask(complete, "s", "u", Shape, later()).value == 2
    assert len(timeouts) == 2 and max(timeouts) <= 15


def test_invalid_output_twice_returns_none():
    complete, timeouts = replies("", "{}", '{"value": 2}')
    assert ask(complete, "s", "u", Shape, later()) is None
    assert len(timeouts) == 2


def test_unreachable_llm_after_retry_is_a_dependency_error():
    complete, timeouts = replies(TimeoutError(), OSError())
    with pytest.raises(DependencyUnavailable):
        ask(complete, "s", "u", Shape, later())
    assert len(timeouts) == 2


def test_exhausted_budget_makes_no_call():
    complete, timeouts = replies()
    with pytest.raises(DependencyUnavailable):
        ask(complete, "s", "u", Shape, time.monotonic() - 1)
    assert timeouts == []


@pytest.mark.parametrize(
    ("payload", "expected"),
    [({"choices": [{"message": {"content": "{}"}}]}, "{}"), ({"error": "x"}, "")],
)
def test_deepseek_request_and_response(monkeypatch, payload, expected):
    sent = {}

    def fake_urlopen(request, timeout):
        sent.update(json.loads(request.data), timeout=timeout)
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    settings = LLMSettings(
        database_url="postgresql://u:p@localhost/db", deepseek_api_key="sk-secret"
    )
    assert deepseek(settings)("system json", "user", 5) == expected
    assert sent["model"] == "deepseek-flash"
    assert sent["thinking"] == {"type": "disabled"}
    assert sent["timeout"] == 5
    assert "sk-secret" not in repr(settings)
