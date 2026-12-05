"""Response schema of POST /v1/questions (prd.md section 9)."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Outcome = Literal["answered", "not_found", "clarification", "refused"]


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=1000)
    as_of: date | None = None


class Status(BaseModel):
    reference: str
    status: Literal["in_force", "amended", "revoked", "unverified"]
    replaced_by: list[str]


class Source(BaseModel):
    id: str
    origin: Literal["database", "web"]
    title: str
    url: str


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID
    outcome: Outcome
    answer: str
    as_of: date
    statuses: list[Status]
    sources: list[Source]
    web_checked: bool
    disclaimer: str
