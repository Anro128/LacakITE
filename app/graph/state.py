"""Graph state and the validated shapes of LLM output."""

from datetime import date
from typing import Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.schemas import Answer, Outcome, Status

Intent = Literal["content", "status", "history", "verdict", "out_of_scope", "ambiguous"]
# A fixed list, so that no user text can reach the web query through the topic.
TOPICS = (
    "kesusilaan",
    "perjudian",
    "pencemaran nama baik",
    "pemerasan dan pengancaman",
    "berita bohong",
    "ujaran kebencian",
    "ancaman kekerasan",
)


class Reference(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True)

    law: Literal["UU ITE", "KUHP"] = "UU ITE"
    article: str = Field(pattern=r"^\d{1,3}[A-Z]?$")
    paragraph: str | None = Field(default=None, pattern=r"^\d{1,2}[a-z]?$")

    @property
    def label(self) -> str:
        prefix = "KUHP " if self.law == "KUHP" else ""
        suffix = f" ayat ({self.paragraph})" if self.paragraph else ""
        return f"{prefix}Pasal {self.article}{suffix}"


class Analysis(BaseModel):
    intent: Intent
    references: list[Reference] = Field(default=[], max_length=5)
    as_of: date | None = None
    clarifying_question: str | None = Field(default=None, max_length=300)
    needs_recent: bool = False
    topic: str | None = None

    @field_validator("topic", mode="before")
    @classmethod
    def only_known_topics(cls, value: object) -> object:
        return value if value in TOPICS else None


class Draft(BaseModel):
    found: bool
    answer: str = Field(default="", max_length=8000)
    web_answer: str = Field(default="", max_length=3000)
    citations: list[str] = Field(default=[], max_length=60)


class Grade(BaseModel):
    sufficient: bool


class State(TypedDict, total=False):
    request_id: str
    deadline: float
    question: str
    requested_as_of: date | None
    as_of: date
    analysis: Analysis
    references: list[str]
    topic_search: bool
    chunks: list[dict]
    statuses: list[Status]
    sources: dict[str, dict]
    outcome: Outcome
    answer: str
    citations: list[str]
    web_needed: bool
    web_attempted: bool
    web_checked: bool
    web_note: str
    web_answer: str
    result: Answer
