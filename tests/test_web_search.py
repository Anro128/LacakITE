"""The MCP adapter is faked; no test here reaches the network."""

import asyncio
import time
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.tools import web_search
from app.tools.web_search import WebSearchFailed, auth_headers, tavily

RESPONSE = {"results": [{"url": "https://mkri.id/a", "title": "A", "content": "isi", "score": 1}]}


class FakeTool:
    def __init__(self, name, replies):
        self.name, self.replies, self.calls = name, replies, []

    async def ainvoke(self, call):
        self.calls.append(call)
        reply = self.replies.pop(0)
        if reply == "hang":
            await asyncio.sleep(10)
        if isinstance(reply, Exception):
            raise reply
        if reply == "error":
            return SimpleNamespace(status="error", artifact=None)
        return SimpleNamespace(status="success", artifact={"structured_content": reply})


@pytest.fixture
def server(monkeypatch):
    """Install a fake MCP server offering the given tools."""
    monkeypatch.setattr(web_search, "BACKOFF_SECONDS", (0, 0))
    monkeypatch.setattr(web_search, "TIMEOUT_SECONDS", 0.2)

    def install(*replies, extra=()):
        tools = [FakeTool("tavily_search", list(replies)), *extra]

        class Adapter:
            def __init__(self, client):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def list_tools(self):
                return tools

        monkeypatch.setattr(web_search, "MCPAdapter", Adapter)
        return tools[0]

    return install


def search():
    return tavily(None)("UU ITE Pasal 27A", time.monotonic() + 5)


def test_results_come_from_the_allowed_tool_only(server):
    other = FakeTool("tavily_crawl", [])
    tool = server(RESPONSE, extra=[other])
    assert [r.url for r in search()] == ["https://mkri.id/a"]
    arguments = tool.calls[0]["args"]
    assert arguments["query"] == "UU ITE Pasal 27A" and arguments["max_results"] == 5
    assert "mkri.id" in arguments["include_domains"]
    assert other.calls == []


def test_timeout_is_retried_once_then_reported(server):
    tool = server("hang", "hang", RESPONSE)
    start = time.monotonic()
    with pytest.raises(WebSearchFailed, match="timeout"):
        search()
    assert len(tool.calls) == 2 and time.monotonic() - start < 3


def test_unreachable_server(server):
    server(ConnectionError(), ConnectionError())
    with pytest.raises(WebSearchFailed, match="unreachable"):
        search()


def test_transport_error_then_success(server):
    tool = server(ConnectionError(), RESPONSE)
    assert len(search()) == 1 and len(tool.calls) == 2


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ({"code": "monthly_cap_reached", "message": "pay now"}, "service_notice"),
        (None, "invalid_response"),
        ({"results": [{"title": "no url"}]}, "invalid_response"),
        ("error", "tool_error"),
    ],
)
def test_unusable_reply_fails_without_retry(server, reply, reason):
    tool = server(reply, RESPONSE)
    with pytest.raises(WebSearchFailed, match=reason):
        search()
    assert len(tool.calls) == 1


def test_missing_search_tool(server, monkeypatch):
    server()
    monkeypatch.setattr(web_search, "ALLOWED_TOOL", "something_else")
    with pytest.raises(WebSearchFailed, match="tool_unavailable"):
        search()


def test_no_call_when_the_budget_is_used_up(server):
    tool = server(RESPONSE)
    with pytest.raises(WebSearchFailed, match="budget_exhausted"):
        tavily(None)("UU ITE", time.monotonic() - 1)
    assert tool.calls == []


@pytest.mark.parametrize(
    ("key", "headers"),
    [
        (None, {"X-Tavily-Access-Mode": "keyless"}),
        (SecretStr(""), {"X-Tavily-Access-Mode": "keyless"}),
        (SecretStr("tvly-x"), {"Authorization": "Bearer tvly-x"}),
    ],
)
def test_authentication_header(key, headers):
    assert auth_headers(key) == headers
    assert "tvly" not in web_search.URL
