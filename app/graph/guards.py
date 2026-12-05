"""Deterministic guards (prd.md section 8.1)."""

import logging
import re
import unicodedata
from urllib.parse import urlsplit

logger = logging.getLogger("guard")

MAX_QUESTION_LENGTH = 1000
ALLOWED_DOMAINS = frozenset({"peraturan.bpk.go.id", "peraturan.go.id", "mkri.id", "www.mkri.id"})

# Order matters: a 16 digit ID number must not be half masked as a phone number.
PII_PATTERNS = [
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[email]"),
    (re.compile(r"(?<!\d)(?:\d[ .-]?){15}\d(?!\d)"), "[nomor identitas]"),
    # The lookbehind keeps amounts such as Rp1.000.000.000 intact.
    (re.compile(r"(?<![\w.,])(?:\+\d{1,3}|0)(?:[ .()-]{0,2}\d){8,13}(?!\d)"), "[telepon]"),
]
URL = re.compile(r"(?:https?://|www\.)[^\s\])>\"']+", re.IGNORECASE)
SOURCE_ID = re.compile(r"\b[VCR]\d+\b")


class InvalidInput(ValueError):
    """The question is rejected; the API maps this to 422."""


class GuardFailure(RuntimeError):
    """A guard raised unexpectedly; the request stops with a generic error."""


def log_decision(request_id: str, guard: str, reason: str) -> None:
    logger.info("request_id=%s guard=%s reason=%s", request_id, guard, reason)


def input_guard(question: str) -> str:
    """Return the question without control characters and with personal data masked."""
    text = "".join(" " if c in "\t\r\n" else c for c in question)
    text = "".join(c for c in text if not unicodedata.category(c).startswith("C")).strip()
    if not 1 <= len(text) <= MAX_QUESTION_LENGTH:
        raise InvalidInput(f"question must have 1 to {MAX_QUESTION_LENGTH} characters")
    for pattern, replacement in PII_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def is_allowed_url(url: str) -> bool:
    parts = urlsplit(url if "://" in url else f"https://{url}")
    return parts.scheme in ("http", "https") and parts.hostname in ALLOWED_DOMAINS


def links_are_allowed(text: str) -> bool:
    return all(is_allowed_url(url.rstrip(".,;:")) for url in URL.findall(text))


def check_answer(answer: str, citations: list[str], sources: dict[str, dict]) -> str | None:
    """Return the reason code of the first failed check, or None."""
    cited = set(citations) | set(SOURCE_ID.findall(answer))
    if not citations or not cited <= sources.keys():
        return "unknown_source"
    if not links_are_allowed(answer):
        return "disallowed_link"
    if not all(is_allowed_url(sources[i]["url"]) for i in cited):
        return "disallowed_source_url"
    return None
