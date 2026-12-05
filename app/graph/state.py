"""Graph state and the validated shapes of LLM output."""

from datetime import date
from typing import Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas import Answer, Outcome, Status

Intent = Literal["content", "status", "history", "verdict", "out_of_scope", "ambiguous"]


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


class Draft(BaseModel):
    found: bool
    answer: str = Field(default="", max_length=4000)
    citations: list[str] = Field(default=[], max_length=30)


class State(TypedDict, total=False):
    request_id: str
    deadline: float
    question: str
    requested_as_of: date | None
    as_of: date
    analysis: Analysis
    references: list[str]
    chunks: list[dict]
    statuses: list[Status]
    sources: dict[str, dict]
    outcome: Outcome
    answer: str
    citations: list[str]
    result: Answer
