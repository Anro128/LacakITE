"""DeepSeek chat completion with validated JSON output."""

import http.client
import json
import time
import urllib.request
from collections.abc import Callable
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.config import LLMSettings

API_URL = "https://api.deepseek.com/chat/completions"
CALL_TIMEOUT_SECONDS = 15
ATTEMPTS = 2
MAX_TOKENS = 1500
MAX_RESPONSE_BYTES = 1_000_000

# (system prompt, user message, timeout in seconds) -> raw model text
Complete = Callable[[str, str, float], str]
Output = TypeVar("Output", bound=BaseModel)


class DependencyUnavailable(RuntimeError):
    """The LLM could not be reached in time; the API maps this to 503."""


def deepseek(settings: LLMSettings) -> Complete:
    def complete(system: str, user: str, timeout: float) -> str:
        body = {
            "model": settings.llm_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_object"},
            # Thinking is on by default and does not fit the 15 second limit.
            "thinking": {"type": "disabled"},
            "temperature": 0,
            "max_tokens": MAX_TOKENS,
        }
        request = urllib.request.Request(
            API_URL,
            data=json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {settings.deepseek_api_key.get_secret_value()}",
                "Content-Type": "application/json",
            },
        )
        deadline = time.monotonic() + timeout
        received = bytearray()
        with urllib.request.urlopen(request, timeout=timeout) as response:
            # The socket timeout restarts on every read, so the total time is checked too.
            while block := response.read1(65536):
                received += block
                if time.monotonic() > deadline or len(received) > MAX_RESPONSE_BYTES:
                    raise TimeoutError("LLM response exceeded its limits")
        try:
            return json.loads(received)["choices"][0]["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError):
            return ""

    return complete


def ask(
    complete: Complete,
    system: str,
    user: str,
    model: type[Output],
    deadline: float,
    attempts: int = ATTEMPTS,
) -> Output | None:
    """Call the LLM, by default with one retry. None means the output stayed invalid."""
    failure: Exception | None = None
    for _ in range(attempts):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise DependencyUnavailable("request budget exhausted")
        try:
            text = complete(system, user, min(CALL_TIMEOUT_SECONDS, remaining))
            return model.model_validate_json(text)
        except ValidationError:
            failure = None
        except (OSError, http.client.HTTPException) as error:
            failure = error
    if failure:
        raise DependencyUnavailable(f"LLM call failed: {type(failure).__name__}") from failure
    return None
