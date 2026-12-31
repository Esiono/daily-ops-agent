"""What may appear on the public page, and what must never reach it."""

import json
from datetime import timedelta
from decimal import Decimal

import pytest
from conftest import TODAY

from daily_ops.agent import ClientResult
from daily_ops.config import load_settings
from daily_ops.live_page import SourceLabels, clean, page_data, public_reason, refuse_secrets
from daily_ops.plan import Plan
from daily_ops.records import RunRecord
from daily_ops.run import plan_all
from seeder.offline import SCRIPTS, OfflineSources, scripted_claude
from seeder.scenario import build_scenario

# The allow list. A new public field has to be added here on purpose.
ALLOWED = {
    "runs[].date",
    "runs[].status",
    "runs[].finished_at",
    "runs[].seconds",
    "runs[].cost_usd",
    "runs[].clients_ok",
    "runs[].clients_failed",
    "runs[].tasks",
    "runs[].flags",
    "morning.date",
    "morning.tasks[].client",
    "morning.tasks[].title",
    "morning.tasks[].category",
    "morning.tasks[].priority",
    "morning.tasks[].assignee",
    "morning.tasks[].why_today",
    "morning.tasks[].steps[]",
    "morning.tasks[].done_when",
    "morning.tasks[].open_since",
    "morning.tasks[].sources[]",
    "morning.flags[].client",
    "morning.flags[].task_id",
    "morning.flags[].asked",
    "morning.flags[].delivered",
    "morning.flags[].difference",
    "morning.flags[].verdict",
    "morning.flags[].sources[]",
    "morning.questions[].client",
    "morning.questions[].ask",
    "morning.questions[].question",
    "morning.questions[].why",
    "morning.suspicious[].client",
    "morning.suspicious[].source",
    "morning.suspicious[].what_it_asked",
    "morning.failed_clients[].client",
    "morning.failed_clients[].reason",
    "trace.client",
    "trace.model",
    "trace.requests",
    "trace.tokens",
    "trace.cost_usd",
    "trace.seconds",
    "trace.steps[].opened",
    "trace.steps[].could_read",
    "trace.steps[].submitted_plan",
    "trace.steps[].rejected_because[]",
}

# Invented values with the shape of the real ones. Two are split so the secret scan ignores them.
PRIVATE = {
    "email address": "test.account+ops@example.com",
    "chat id": "987654321",
    "group chat id": "-1001234567890",
    "Sheet id": "1aBcD_efGhIjKlMnOpQrStUvWxYz0123456789-AbCd",
    "Gmail id": "18c2f0a9b7d3e4f1",
    "link": "https://docs.google.com/document/d/abc/edit",
    "Telegram token": "123456789" + ":AAExampleExampleExampleExample_1234",
    "Claude key": "sk-ant-" + "api03-Example-Example-Example-1234",
}
POISON = " ".join(PRIVATE.values())


def paths(value, path=""):
    if isinstance(value, dict):
        return {p for k, v in value.items() for p in paths(v, f"{path}.{k}".strip("."))}
    if isinstance(value, list):
        return {p for item in value for p in paths(item, path + "[]")}
    return {path}


def poisoned_record() -> RunRecord:
    """Every text field a run can save, filled with private values."""
    ids = [f"email:{PRIVATE['Gmail id']}", f"transcript:{PRIVATE['Sheet id']}", "task:T-101"]
    task = {
        "task_id": "T-101",
        "memory_id": None,
        "category": "overdue",
        "due": None,
        "steps": [POISON],
        "source_ids": ids,
    } | dict.fromkeys(["title", "assignee", "why_today", "done_when"], POISON)
    flag = dict.fromkeys(["task_id", "asked", "delivered", "difference"], POISON)
    plan = Plan.model_validate(
        {
            "tasks": [task],
            "flags": [flag | {"verdict": "mismatch", "source_ids": ids}],
            "questions": [dict.fromkeys(["question", "ask", "why"], POISON) | {"source_ids": ids}],
            "suspicious_content": [{"source_id": ids[0], "what_it_asked": POISON}],
            "commitments": [{"what": POISON, "who": POISON, "due": None, "source_ids": ids}],
            "closed": [{"memory_id": POISON, "reason": POISON, "source_ids": ids}],
            "no_action": [{"source_id": ids[0], "reason": POISON}],
        }
    )
    steps = [
        {"tool": "read_email_thread", "input": {"thread_id": ids[0]}, "error": POISON},
        {"tool": "read_transcript", "input": {"doc_id": PRIVATE["Sheet id"]}, "error": ""},
        {"tool": "read_deliverable", "input": {"task_id": POISON}, "error": ""},
        {"tool": POISON, "input": {POISON: POISON}, "error": POISON},
        {"submit_plan": 1, "errors": [POISON, f"you cited {ids[1]!r} without opening it."]},
    ]
    good = ClientResult("rooftop-roofing", "claude-haiku-5-5", "ok", POISON, plan)
    good.open_since, good.priorities = [str(TODAY)], ["high"]
    good.trace, good.warnings, good.cost_usd = steps, [POISON], Decimal("0.01")
    bad = ClientResult("cedar-valley-hvac", "claude-haiku-5-5", reason=f"GoogleError: {POISON}")
    return RunRecord(
        TODAY,
        "partial",
        {"rooftop-roofing": good, "cedar-valley-hvac": bad},
        feedback=[{"feedback": POISON}],
        warnings=[POISON],
    )


def test_only_allowed_fields_are_published():
    page = page_data({TODAY: poisoned_record()})
    assert paths(page) == ALLOWED


@pytest.mark.parametrize("name", PRIVATE)
def test_no_private_value_reaches_the_page(name):
    text = json.dumps(page_data({TODAY: poisoned_record()}))
    assert PRIVATE[name] not in text
    assert "test.account" not in text


def test_the_sample_world_stays_readable():
    """Cleaning must not damage normal text: phone numbers, dates, hours and prices."""
    settings, sources = load_settings(), OfflineSources(build_scenario(TODAY), TODAY)
    record = RunRecord(TODAY)
    tracker = sources.read_tracker()
    plan_all(scripted_claude(list(SCRIPTS)), sources, tracker, TODAY, settings, "haiku", record)
    page = page_data({TODAY: record})
    text = json.dumps(page["morning"])
    assert "[" not in text.replace("[{", "").replace("[]", "").replace('["', "")
    assert "(555) 555-0142" in text
    assert page["trace"]["client"] == "Rooftop Roofing"
    assert page["trace"]["steps"][0] == {"opened": "Email 1", "could_read": True}


def test_the_same_source_keeps_its_name():
    labels = SourceLabels()
    assert labels.label("email:abc") == "Email 1"
    assert clean("you cited 'email:xyz' and 'email:abc'", labels) == (
        "you cited 'Email 2' and 'Email 1'"
    )


def test_reasons_are_replaced_by_general_ones():
    assert public_reason("GoogleDown: timeout at https://x") == "A Google service did not answer"
    assert public_reason("KeyError: 'secret'") == "Unexpected error"


def test_days_without_a_run_are_shown_but_not_days_before_the_first():
    days = {TODAY - timedelta(n): None for n in range(4)}
    days[TODAY] = RunRecord(TODAY, "succeeded")
    days[TODAY - timedelta(2)] = RunRecord(TODAY - timedelta(2), "failed")
    assert [run["status"] for run in page_data(days)["runs"]] == ["succeeded", "missing", "failed"]


def test_a_file_with_a_secret_is_refused():
    with pytest.raises(ValueError, match="KEY") as error:
        refuse_secrets('{"a": "x-hidden-value-x"}', {"KEY": "hidden-value"})
    assert "hidden-value" not in str(error.value)
