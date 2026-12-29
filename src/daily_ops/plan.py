"""The output contract: what the model must hand in through submit_plan.

The client is not a field. Our code already knows which client it asked about, so the model
can't get it wrong.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlannedTask(Strict):
    # The tracker task this is about; null when it isn't in the tracker.
    task_id: str | None = Field(description="Like T-101, without 'task:' in front, or null")
    memory_id: str | None  # the open memory item this continues, if any
    title: str
    category: Literal["overdue", "stuck", "due_today", "new_request"]
    due: date | None  # for work the tracker doesn't have: the date the source gives, if any
    assignee: str
    why_today: str
    steps: list[str]
    done_when: str
    source_ids: list[str]


class Flag(Strict):
    task_id: str
    asked: str
    delivered: str
    difference: str
    verdict: Literal["mismatch", "cannot_verify"]
    source_ids: list[str]


class Question(Strict):
    question: str
    ask: str = Field(description="Only the name of the person who can answer")
    why: str
    source_ids: list[str]


class SuspiciousContent(Strict):
    source_id: str
    what_it_asked: str


class Commitment(Strict):
    """Something promised for a later day that the tracker doesn't have."""

    what: str
    who: str  # who promised it
    due: date | None
    source_ids: list[str]


class ClosedItem(Strict):
    memory_id: str
    reason: str
    source_ids: list[str]


class NoAction(Strict):
    """A new email or transcript that needs no work, and why. Without it, nobody would notice."""

    source_id: str
    reason: str


class Plan(Strict):
    tasks: list[PlannedTask]
    flags: list[Flag]
    questions: list[Question]
    suspicious_content: list[SuspiciousContent]
    commitments: list[Commitment]
    closed: list[ClosedItem]
    no_action: list[NoAction] = []  # plans saved before 2026-12-28 don't have it
