"""Turn a run record into the Today tab, the summary email and the Telegram message.

Only text is built here. Recipients come from configuration, in delivery.py.
"""

from daily_ops.guardrails import asks_for_secrets, changes_something_sensitive
from daily_ops.priority import PRIORITIES
from daily_ops.records import RunRecord

TODAY_COLUMNS = [
    "date",
    "type",
    "client",
    "priority",
    "assignee",
    "title",
    "why today",
    "steps",
    "done when",
    "tracker task",
    "open since",
    "sources",
    "Feedback",
]
LOG_COLUMNS = [
    "date",
    "status",
    "clients ok",
    "clients failed",
    "tasks",
    "flags",
    "cost",
    "duration",
]


def safe_cell(text: str) -> str:
    """Stop Sheets from reading text as a formula.

    The text comes from a model that read outside email. A cell like =IMPORTDATA("https://...")
    would send data out as soon as the Sheet opened. A leading apostrophe marks plain text.
    """
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def how_to_confirm(question) -> str:
    """A forged email asks for money or access. Answering that email would ask the attacker."""
    text = f"{question.question} {question.why}"
    if asks_for_secrets(text) or changes_something_sensitive(text):
        return (
            " Confirm it by phone or with another contact you already have on file. An answer from "
            "the address that asked doesn't count."
        )
    return ""


def all_items(record: RunRecord, kind: str) -> list[tuple[str, object]]:
    """(client id, item) for every client. kind is a Plan field, like "tasks"."""
    return [
        (client_id, item)
        for client_id, result in record.results.items()
        if result.plan
        for item in getattr(result.plan, kind)
    ]


def tasks_by_priority(record: RunRecord) -> list[tuple[str, tuple]]:
    """(client id, (task, the day it was first given out, priority)), most important first."""
    tasks = [
        (client_id, entry)
        for client_id, result in record.results.items()
        if result.plan
        for entry in zip(result.plan.tasks, result.open_since, result.priorities, strict=True)
    ]
    return sorted(tasks, key=lambda entry: PRIORITIES.index(entry[1][2]))


def today_rows(record: RunRecord, names: dict[str, str]) -> list[list[str]]:
    """The whole Today tab. Feedback already written today stays next to its row."""
    rows = []

    def add(kind: str, client_id: str, title: str, **cells: str) -> None:
        cells |= {"date": record.day.isoformat(), "type": kind, "title": title}
        cells["client"] = names.get(client_id, client_id)
        row = [safe_cell(cells.get(column, "")) for column in TODAY_COLUMNS]
        for entry in record.feedback:
            about = (entry["type"], entry["client"], entry["title"])
            if entry["same_day"] and about == (kind, cells["client"], title):
                row[-1] = safe_cell(entry["feedback"])
        rows.append(row)

    for result in record.failed_clients():
        why = {"why today": result.reason}
        add("needs human review", result.client_id, "No plan for this client", **why)
    for client_id, (task, since, priority) in tasks_by_priority(record):
        add(
            f"task: {task.category}",
            client_id,
            task.title,
            priority=priority,
            assignee=task.assignee,
            steps="\n".join(f"{n}. {step}" for n, step in enumerate(task.steps, start=1)),
            sources=", ".join(task.source_ids),
            **{
                "why today": task.why_today,
                "done when": task.done_when,
                "tracker task": task.task_id or "",
                "open since": since,
            },
        )
    for client_id, flag in all_items(record, "flags"):
        add(
            f"flag: {flag.verdict}",
            client_id,
            flag.difference,
            sources=", ".join(flag.source_ids),
            **{
                "why today": f"Asked: {flag.asked}\nDelivered: {flag.delivered}",
                "tracker task": flag.task_id,
            },
        )
    for client_id, question in all_items(record, "questions"):
        add(
            "question",
            client_id,
            f"Ask {question.ask}: {question.question}",
            sources=", ".join(question.source_ids),
            **{"why today": question.why + how_to_confirm(question)},
        )
    for client_id, item in all_items(record, "suspicious_content"):
        add("suspicious text", client_id, item.what_it_asked, sources=item.source_id)
    return [TODAY_COLUMNS, *rows]


def log_row(record: RunRecord) -> list[str]:
    failed = record.failed_clients()
    return [
        record.day.isoformat(),
        record.status,
        str(len(record.results) - len(failed)),
        ", ".join(r.client_id for r in failed),
        str(len(all_items(record, "tasks"))),
        str(len(all_items(record, "flags"))),
        f"{record.cost_usd:.4f}",
        f"{record.seconds:.0f} s",
    ]


def counts(record: RunRecord) -> str:
    tasks, flags = len(all_items(record, "tasks")), len(all_items(record, "flags"))
    failed = len(record.failed_clients())
    text = f"{tasks} tasks, {flags} flags"
    return text + (f", {failed} clients need review" if failed else "")


def failure_lines(record: RunRecord, names: dict[str, str]) -> list[str]:
    return [f"- {names.get(r.client_id, r.client_id)}: {r.reason}" for r in record.failed_clients()]


def email_text(record: RunRecord, names: dict[str, str], sheet_url: str) -> tuple[str, str]:
    """Subject and plain text body."""
    lines = [f"{counts(record)}. Details: {sheet_url}"]
    if record.failed_clients():
        lines += ["", "NEEDS HUMAN REVIEW", *failure_lines(record, names)]
    for client_id, result in record.results.items():
        plan = result.plan
        if plan is None:
            continue
        lines += ["", names.get(client_id, client_id).upper()]
        planned = zip(plan.tasks, result.open_since, result.priorities, strict=True)
        for task, since, priority in planned:
            age = "" if since == str(record.day) else f", open since {since}"
            lines.append(f"- [{priority}] {task.title} ({task.assignee}{age})")
        lines += [f"- [flag] {f.task_id}: {f.difference}" for f in plan.flags]
        lines += [
            f"- [question for {q.ask}] {q.question}{how_to_confirm(q)}" for q in plan.questions
        ]
        lines += [
            f"- [suspicious text, not followed] {s.source_id}: {s.what_it_asked}"
            for s in plan.suspicious_content
        ]
        lines += [f"- [read, no action] {n.source_id}: {n.reason}" for n in plan.no_action]
        if not (plan.tasks or plan.flags or plan.questions or plan.suspicious_content):
            lines.append("- Nothing to do today.")
    warnings = record.warnings + [w for r in record.results.values() for w in r.warnings]
    if warnings:
        lines += ["", "WARNINGS", *[f"- {warning}" for warning in warnings]]
    return f"Daily Ops {record.day}: {counts(record)}", "\n".join(lines) + "\n"


def telegram_text(record: RunRecord, names: dict[str, str]) -> str:
    """Short: counts, failures and the first three tasks to do."""
    lines = [f"Daily Ops {record.day}: {counts(record)}"]
    if record.failed_clients():
        lines += ["", "Needs human review:", *failure_lines(record, names)]
    top = [(c, task) for c, (task, _, _) in tasks_by_priority(record)][:3]
    if top:
        lines += ["", "Top priorities:"]
        lines += [f"- {names.get(c, c)}: {t.title[:150]} ({t.assignee})" for c, t in top]
    return "\n".join(lines)[:4000]  # Telegram refuses messages over 4096 characters
