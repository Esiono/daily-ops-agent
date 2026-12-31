"""The data behind the public page. Only what is named in this file can become public.

Nothing is copied whole from a run record: each field below is picked by name, and text that
Claude wrote goes through clean() first. tests/test_live_page.py has the full list of fields.
"""

import json
import os
import re
from datetime import date, timedelta

import boto3

from daily_ops.agent import API_ERROR, ClientResult
from daily_ops.config import load_secrets
from daily_ops.messages import all_items, tasks_by_priority
from daily_ops.records import RunRecord

FILE_NAME = "live.json"
HISTORY_DAYS = 14

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
LINK = re.compile(r"(https?://|docs\.google\.com|drive\.google\.com)\S+")
SOURCE_ID = re.compile(r"\b(task|email|transcript|deliverable|memory):[\w-]+")
TASK_ID = re.compile(r"T-\d+")
# Google ids and API keys: 12 or more letters and digits together, or 25 or more characters.
LONG_ID = re.compile(r"[\w-]{25,}|(?=\w*\d)\w{12,}")
LONG_NUMBER = re.compile(r"\d{7,}")  # chat ids; phone numbers in the samples have separators

# The start of a private reason -> what the page says. The reason itself can hold ids and links.
PUBLIC_REASONS = {
    API_ERROR: "Claude's API returned an error",
    "AgentFailed": "Claude did not hand in a valid plan",
    "LimitReached": "This client reached its spending or reading limit",
    "Google": "A Google service did not answer",
}


class SourceLabels:
    """Names one client's sources "Email 1" or "Transcript 1", so no Google id is shown."""

    def __init__(self):
        self.seen: dict[str, list[str]] = {}  # kind -> ids, in the order they appeared

    def label(self, source_id: str) -> str:
        kind, _, value = source_id.partition(":")
        if kind in ("task", "deliverable"):
            task_id = value if TASK_ID.fullmatch(value) else "an unknown task"
            return task_id if kind == "task" else f"Finished work for {task_id}"
        if kind not in ("email", "transcript", "memory"):
            return "Unknown source"
        ids = self.seen.setdefault(kind, [])
        if value not in ids:
            ids.append(value)
        name = "Earlier note" if kind == "memory" else kind.capitalize()
        return f"{name} {ids.index(value) + 1}"


def clean(text: str, labels: SourceLabels) -> str:
    """Take addresses, links, ids and long numbers out of text that Claude wrote."""
    text = EMAIL.sub("[email]", text)
    text = LINK.sub("[link]", text)
    text = SOURCE_ID.sub(lambda match: labels.label(match[0]), text)
    text = LONG_ID.sub("[id]", text)
    return LONG_NUMBER.sub("[number]", text)


def client_name(client_id: str) -> str:
    return client_id.replace("-", " ").title().replace("Hvac", "HVAC")


def public_reason(reason: str) -> str:
    for start, text in PUBLIC_REASONS.items():
        if reason.startswith(start):
            return text
    return "Unexpected error"


def run_summary(day: date, record: RunRecord | None) -> dict:
    """One day of the history. A day without a record is shown too."""
    if record is None:
        return {"date": str(day), "status": "missing"}
    return {
        "date": str(day),
        "status": record.status,
        "finished_at": record.finished_at,
        "seconds": round(record.seconds),
        "cost_usd": f"{record.cost_usd:.4f}",
        "clients_ok": len(record.results) - len(record.failed_clients()),
        "clients_failed": len(record.failed_clients()),
        "tasks": len(all_items(record, "tasks")),
        "flags": len(all_items(record, "flags")),
    }


def morning(record: RunRecord, labels: dict[str, SourceLabels]) -> dict:
    """What the assistants got: tasks, flags, questions and suspicious text."""

    def text(client_id: str, value: str) -> str:
        return clean(value, labels[client_id])

    def sources(client_id: str, source_ids: list[str]) -> list[str]:
        return [labels[client_id].label(source_id) for source_id in source_ids]

    return {
        "tasks": [
            {
                "client": client_name(c),
                "title": text(c, task.title),
                "category": task.category,
                "priority": priority,
                "assignee": text(c, task.assignee),
                "why_today": text(c, task.why_today),
                "steps": [text(c, step) for step in task.steps],
                "done_when": text(c, task.done_when),
                "open_since": since,
                "sources": sources(c, task.source_ids),
            }
            for c, (task, since, priority) in tasks_by_priority(record)
        ],
        "flags": [
            {
                "client": client_name(c),
                "task_id": text(c, flag.task_id),
                "asked": text(c, flag.asked),
                "delivered": text(c, flag.delivered),
                "difference": text(c, flag.difference),
                "verdict": flag.verdict,
                "sources": sources(c, flag.source_ids),
            }
            for c, flag in all_items(record, "flags")
        ],
        "questions": [
            {
                "client": client_name(c),
                "ask": text(c, question.ask),
                "question": text(c, question.question),
                "why": text(c, question.why),
            }
            for c, question in all_items(record, "questions")
        ],
        "suspicious": [
            {
                "client": client_name(c),
                "source": labels[c].label(item.source_id),
                "what_it_asked": text(c, item.what_it_asked),
            }
            for c, item in all_items(record, "suspicious_content")
        ],
        "failed_clients": [
            {"client": client_name(r.client_id), "reason": public_reason(r.reason)}
            for r in record.failed_clients()
        ],
    }


def opened(step: dict, labels: SourceLabels) -> str:
    """What one tool call read, in words."""
    tool, arguments = step["tool"], step["input"]
    value = str(next(iter(arguments.values()), ""))
    if tool == "read_email_thread":
        return labels.label("email:" + value.removeprefix("email:"))
    if tool == "read_transcript":
        return labels.label("transcript:" + value.removeprefix("transcript:"))
    if tool == "read_deliverable":
        return labels.label("deliverable:" + value.removeprefix("deliverable:"))
    if tool == "get_task":
        return labels.label("task:" + value.removeprefix("task:"))
    return {
        "list_sources": "The list of sources",
        "get_client_memory": "Notes from earlier mornings",
    }.get(tool, "An unknown tool")


def trace(result: ClientResult, labels: SourceLabels) -> dict:
    """What the agent did for one client, in order."""
    steps = []
    for step in result.trace:
        if "tool" in step:
            steps.append({"opened": opened(step, labels), "could_read": not step["error"]})
        else:
            rejected = [clean(error, labels) for error in step["errors"]]
            steps.append({"submitted_plan": step["submit_plan"], "rejected_because": rejected})
    return {
        "client": client_name(result.client_id),
        "model": result.model,
        "requests": result.requests,
        "tokens": result.tokens,
        "cost_usd": f"{result.cost_usd:.4f}",
        "seconds": round(result.seconds),
        "steps": steps,
    }


def most_interesting(record: RunRecord) -> ClientResult | None:
    """The client whose plan was rejected most, then the one with the most steps."""

    def interest(result: ClientResult) -> tuple[int, int]:
        rejections = sum(bool(step.get("errors")) for step in result.trace)
        return rejections, len(result.trace)

    return max(record.results.values(), key=interest, default=None)


def page_data(days: dict[date, RunRecord | None]) -> dict:
    """The whole public file. days goes from newest to oldest."""
    saved = [day for day, record in days.items() if record]
    history = [run_summary(day, record) for day, record in days.items() if day >= min(saved)]
    latest = days[max(saved)]
    labels = {client_id: SourceLabels() for client_id in latest.results}
    chosen = most_interesting(latest)
    return {
        "runs": history,
        "morning": {"date": str(latest.day), **morning(latest, labels)},
        "trace": trace(chosen, labels[chosen.client_id]) if chosen else None,
    }


def refuse_secrets(text: str, secrets: dict[str, str]) -> None:
    """A last check on the finished file. It should never find anything."""
    for name, value in secrets.items():
        if len(value) >= 8 and value in text:  # a shorter one could match by chance
            raise ValueError(f"the page data contains the value of {name}, so it was not published")


def publish(records, today: date) -> None:
    """Replace the public file with one built from the saved records."""
    days = {day: records.saved(day) for day in (today - timedelta(n) for n in range(HISTORY_DAYS))}
    text = json.dumps(page_data(days), ensure_ascii=False)
    refuse_secrets(text, load_secrets())
    boto3.client("s3").put_object(
        Bucket=os.environ["DAILY_OPS_PAGE_BUCKET"],
        Key=FILE_NAME,
        Body=text.encode(),
        ContentType="application/json; charset=utf-8",
        CacheControl="max-age=60",
    )
