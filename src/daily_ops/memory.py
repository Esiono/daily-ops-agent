"""What the agent remembers about each client between mornings.

Three kinds of notes, each with a date and a source:
- tasks it already gave out, so the same one isn't issued twice and its age is known
- promises found in emails or meetings that are not in the tracker yet
- corrections people wrote in the Feedback column

Claude reads these notes but never writes them. Code updates them from a plan that passed the
validator. They started as text from outside, so Claude gets them back labeled as untrusted, with
the source they came from. Notes are context, not instructions, and they expire.
"""

import hashlib
import re
from datetime import date, timedelta
from pathlib import Path

from pydantic import BaseModel

from daily_ops.config import write_private
from daily_ops.guardrails import asks_for_secrets, changes_something_sensitive
from daily_ops.plan import Plan


class Item(BaseModel):
    id: str
    kind: str  # "task" or "commitment"
    text: str
    tracker_task: str | None = None  # set when the tracker already has it
    due: date | None = None  # only for commitments
    source_ids: list[str]
    first_seen: date
    last_seen: date
    open: bool = True
    closed_because: str = ""


class Correction(BaseModel):
    id: str
    day: date
    about: str  # the row the person commented on
    text: str


class Memory(BaseModel):
    items: list[Item] = []
    corrections: list[Correction] = []
    last_planned: date | None = None  # the last day this client got a valid plan

    def find(self, item_id: str | None) -> Item | None:
        return next((item for item in self.items if item.id == item_id), None)

    def open_untracked(self) -> list[Item]:
        """Open notes that only live here, because the tracker has no row for them."""
        return [item for item in self.items if item.open and item.tracker_task is None]


class LocalMemory:
    """One JSON file per client. On AWS the same JSON is in DynamoDB (dynamo.py)."""

    def __init__(self, folder: Path):
        self.folder = folder

    def load(self, client_id: str) -> Memory:
        path = self.folder / f"{client_id}.json"
        return Memory.model_validate_json(path.read_text("utf-8")) if path.exists() else Memory()

    def save(self, client_id: str, memory: Memory) -> None:
        new = self.folder / f"{client_id}.json.new"
        write_private(new, memory.model_dump_json(indent=2) + "\n")
        new.replace(self.folder / f"{client_id}.json")


def key_words(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9]+", text.lower()) if len(word) > 3}


def same_thing(text: str, source_ids: list[str], item: Item) -> bool:
    """The same source, and at least half of the shorter text's words in common.

    Claude words a task differently every day, so comparing titles exactly would never match.
    """
    ours, theirs = key_words(text), key_words(item.text)
    if not ours or not theirs or not set(source_ids) & set(item.source_ids):
        return False
    return len(ours & theirs) >= min(len(ours), len(theirs)) / 2


def remember_plan(memory: Memory, plan: Plan, today: date) -> None:
    """Update the notes from an accepted plan. Doing it twice for one plan changes nothing."""
    memory.last_planned = today
    planned_ids = set()
    for number, task in enumerate(plan.tasks, start=1):
        first_seen = today
        if task.task_id:
            item_id = task.task_id
            earlier = memory.find(task.memory_id)
            if earlier:
                first_seen = earlier.first_seen  # its age moves with it to the tracker row
                close(earlier, today, f"now in the tracker as {task.task_id}")
        else:
            item_id = task.memory_id or f"{today}-{number}"
        planned_ids.add(item_id)
        item = memory.find(item_id)
        if item is None:
            item = Item(
                id=item_id,
                kind="task",
                text=task.title,
                tracker_task=task.task_id,
                source_ids=task.source_ids,
                first_seen=first_seen,
                last_seen=today,
            )
            memory.items.append(item)
        if not item.open:  # a tracker task that went quiet and is late again
            item.open, item.closed_because, item.first_seen = True, "", today
        item.kind = "task"  # a promise becomes a task once it is given out
        item.last_seen = today

    for number, promise in enumerate(plan.commitments, start=1):
        known = [i for i in memory.items if same_thing(promise.what, promise.source_ids, i)]
        if known:
            known[0].last_seen = max(known[0].last_seen, today)
            continue
        memory.items.append(
            Item(
                id=f"{today}-c{number}",
                kind="commitment",
                text=f"{promise.who}: {promise.what}",
                due=promise.due,
                source_ids=promise.source_ids,
                first_seen=today,
                last_seen=today,
            )
        )

    for closed in plan.closed:
        item = memory.find(closed.memory_id)
        if item:
            close(item, today, safe_reason(closed.reason))
    suspicious = {item.source_id for item in plan.suspicious_content}
    for item in memory.open_untracked():
        if f"memory:{item.id}" in suspicious:
            close(item, today, "reported as suspicious")
    for item in memory.items:
        if item.open and item.tracker_task and item.id not in planned_ids:
            close(item, today, "the tracker no longer shows it as late, due or stuck")


def safe_reason(reason: str) -> str:
    """Claude may explain that a note asked for passwords. Those words don't go into memory."""
    if asks_for_secrets(reason) or changes_something_sensitive(reason):
        return "closed by an earlier plan"
    return reason


def close(item: Item, today: date, reason: str) -> None:
    item.open, item.closed_because, item.last_seen = False, reason, today


def add_correction(memory: Memory, entry: dict, today: date) -> None:
    """Save one Feedback cell. Reading the same cell again doesn't add it twice."""
    about = f"{entry['type']}: {entry['title']}"
    digest = hashlib.sha256(f"{entry['date']}|{about}|{entry['feedback']}".encode()).hexdigest()
    correction_id = f"feedback-{digest[:8]}"
    if correction_id not in {c.id for c in memory.corrections}:
        note = Correction(id=correction_id, day=today, about=about, text=entry["feedback"])
        memory.corrections.append(note)


def forget_old(memory: Memory, today: date, days: int) -> None:
    oldest = today - timedelta(days=days)
    memory.items = [item for item in memory.items if item.last_seen >= oldest]
    memory.corrections = [note for note in memory.corrections if note.day >= oldest]


def open_since(memory: Memory, plan: Plan, today: date) -> list[str]:
    """For each planned task, the day it was first given out."""
    dates = []
    for task in plan.tasks:
        item = memory.find(task.memory_id) or memory.find(task.task_id)
        dates.append(str(item.first_seen if item and item.open else today))
    return dates


def labeled(origin: str, content) -> dict:
    """Text that someone outside our code wrote, with where it came from."""
    return {"origin": origin, "untrusted_content": content}


def saved_from(item: Item) -> str:
    return f"note saved from {', '.join(item.source_ids)}"


def memory_view(memory: Memory, today: date) -> dict:
    """The notes as Claude sees them, with ages computed here."""
    return {
        "open": [
            {
                "memory_id": item.id,
                "source_id": f"memory:{item.id}",
                "kind": item.kind,
                "first_seen": str(item.first_seen),
                "days_open": (today - item.first_seen).days,
                "due": str(item.due) if item.due else None,
                **labeled(saved_from(item), {"text": item.text}),
            }
            for item in memory.open_untracked()
        ],
        "closed": [
            labeled(saved_from(item), {"text": item.text, "closed_because": item.closed_because})
            for item in memory.items
            if not item.open and item.tracker_task is None
        ],
        "team_feedback": [
            {
                "source_id": f"memory:{note.id}",
                "date": str(note.day),
                **labeled("the sheet's Feedback column", {"about": note.about, "text": note.text}),
            }
            for note in memory.corrections
        ],
    }
