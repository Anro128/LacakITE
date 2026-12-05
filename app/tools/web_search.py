"""Tavily search over MCP. The only module that touches the beta langchain.mcp API."""

import asyncio
import logging
import random
import time
from collections.abc import Callable

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from langchain.mcp import MCPAdapter
from pydantic import BaseModel, Field, SecretStr, ValidationError

from app.graph.guards import ALLOWED_DOMAINS, ALLOWED_TOOL, MAX_WEB_RESULTS

URL = "https://mcp.tavily.com/mcp/"
TIMEOUT_SECONDS = 8
ATTEMPTS = 2
BACKOFF_SECONDS = (0.5, 1.0)

logger = logging.getLogger("web_search")


class WebSearchFailed(RuntimeError):
    """The web could not be searched. The message is a fixed reason code that is safe to log."""


class WebResult(BaseModel):
    url: str
    title: str = ""
    content: str = ""


class SearchResponse(BaseModel):
    # Error and quota notices have no results list, so they fail validation.
    results: list[WebResult] = Field(max_length=20)


# (query, monotonic deadline) -> unfiltered results
Search = Callable[[str, float], list[WebResult]]


def auth_headers(api_key: SecretStr | None) -> dict[str, str]:
    """The key travels in a header, never in the URL. Without one, keyless access is used."""
    key = api_key.get_secret_value() if api_key else ""
    return {"Authorization": f"Bearer {key}"} if key else {"X-Tavily-Access-Mode": "keyless"}


async def call_tool(headers: dict[str, str], arguments: dict, timeout: float) -> object:
    client = Client(StreamableHttpTransport(URL, headers=headers), timeout=timeout)
    async with MCPAdapter(client) as adapter:
        # The server offers other tools; only the allowed one is ever invoked.
        tools = {tool.name: tool for tool in await adapter.list_tools()}
        if ALLOWED_TOOL not in tools:
            raise WebSearchFailed("tool_unavailable")
        message = await tools[ALLOWED_TOOL].ainvoke(
            {"type": "tool_call", "id": "search", "name": ALLOWED_TOOL, "args": arguments}
        )
    if message.status == "error":
        raise WebSearchFailed("tool_error")
    return (message.artifact or {}).get("structured_content")


def tavily(api_key: SecretStr | None) -> Search:
    def search(query: str, deadline: float) -> list[WebResult]:
        arguments = {
            "query": query,
            "max_results": MAX_WEB_RESULTS,
            "search_depth": "basic",
            "include_domains": sorted(ALLOWED_DOMAINS),
        }
        reason = "budget_exhausted"
        for attempt in range(ATTEMPTS):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            timeout = min(TIMEOUT_SECONDS, remaining)
            try:
                call = call_tool(auth_headers(api_key), arguments, timeout)
                content = asyncio.run(asyncio.wait_for(call, timeout))
            except WebSearchFailed:
                raise
            # Transport and protocol errors share no narrower base class.
            except Exception as error:
                logger.warning("web search attempt failed: %s", type(error).__name__)
                reason = "timeout" if isinstance(error, TimeoutError) else "unreachable"
                if attempt + 1 < ATTEMPTS:
                    pause = random.uniform(*BACKOFF_SECONDS)
                    time.sleep(max(0, min(pause, deadline - time.monotonic())))
                continue
            try:
                return SearchResponse.model_validate(content).results
            except ValidationError as error:
                # Quota and sign-up notices carry a code instead of results; only that fact is kept.
                notice = isinstance(content, dict) and "code" in content
                raise WebSearchFailed("service_notice" if notice else "invalid_response") from error
        raise WebSearchFailed(reason)

    return search
