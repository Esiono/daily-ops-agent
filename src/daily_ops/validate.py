"""Rules a plan must pass. They run in code, so they hold even if the model ignores the prompt."""

from daily_ops.plan import Plan
from daily_ops.tools import ClientWorkspace


def validate(plan: Plan, workspace: ClientWorkspace) -> list[str]:
    """Return every problem as a sentence Claude can act on. An empty list means valid."""
    return [
        *check_sources(plan, workspace),
        *check_tasks(plan, workspace),
        *check_flags(plan, workspace),
        *check_nothing_missed(plan, workspace),
    ]


def check_sources(plan: Plan, workspace: ClientWorkspace) -> list[str]:
    """Each cited id exists for this client, and its content was really opened."""
    cited = [
        (f"{kind} {number}", source_id)
        for kind, items in [
            ("task", plan.tasks),
            ("flag", plan.flags),
            ("question", plan.questions),
        ]
        for number, item in enumerate(items, start=1)
        for source_id in item.source_ids
    ] + [("suspicious_content", item.source_id) for item in plan.suspicious_content]
    known = workspace.source_ids()
    errors = []
    for where, source_id in cited:
        if source_id not in known:
            errors.append(f"{where}: source id {source_id!r} does not exist for this client.")
        # Tracker rows are given to the model up front, so they never need opening.
        elif not source_id.startswith("task:") and source_id not in workspace.opened:
            errors.append(f"{where}: you cited {source_id!r} without opening it.")
    return errors


def check_tasks(plan: Plan, workspace: ClientWorkspace) -> list[str]:
    errors = []
    va_names = {va.name for va in workspace.vas}
    seen = set()
    for number, task in enumerate(plan.tasks, start=1):
        where = f"task {number}"
        if task.assignee not in va_names:
            errors.append(f"{where}: assignee must be one of {sorted(va_names)}.")
        if not task.title.strip() or not task.why_today.strip():
            errors.append(f"{where}: title and why_today can't be empty.")
        if not task.steps or not all(step.strip() for step in task.steps):
            errors.append(f"{where}: steps can't be empty.")
        if not task.done_when.strip():
            errors.append(f"{where}: done_when can't be empty.")
        if not task.source_ids:
            errors.append(f"{where}: cite at least one source id.")
        if task.task_id is None:
            if task.category != "new_request":
                errors.append(f"{where}: category {task.category!r} needs a task_id.")
            continue
        fact = workspace.facts.get(task.task_id)
        if fact is None or fact.task.status == "done":
            errors.append(f"{where}: {task.task_id!r} is not an open task of this client.")
            continue
        if task.task_id in seen:
            errors.append(f"{where}: {task.task_id} is already planned; merge the two.")
        seen.add(task.task_id)
        category_is_true = {
            "overdue": fact.days_overdue > 0,
            "due_today": fact.due_today,
            "stuck": fact.stuck,
            "new_request": True,
        }
        if not category_is_true[task.category]:
            errors.append(f"{where}: the tracker dates say {task.task_id} is not {task.category}.")
    return errors


def check_flags(plan: Plan, workspace: ClientWorkspace) -> list[str]:
    errors = []
    seen = set()
    for number, flag in enumerate(plan.flags, start=1):
        where = f"flag {number}"
        fact = workspace.facts.get(flag.task_id)
        if fact is None or fact.task.status != "done":
            errors.append(f"{where}: {flag.task_id!r} is not a finished task of this client.")
        if flag.task_id in seen:
            errors.append(f"{where}: {flag.task_id} is already flagged; merge the two.")
        seen.add(flag.task_id)
        if not flag.asked.strip() or not flag.difference.strip():
            errors.append(f"{where}: asked and difference can't be empty.")
        if not flag.source_ids:
            errors.append(f"{where}: cite at least one source id.")
    return errors


def check_nothing_missed(plan: Plan, workspace: ClientWorkspace) -> list[str]:
    """Code knows which tasks are late and which work is finished, so it can demand all of them."""
    planned = {task.task_id for task in plan.tasks}
    errors = []
    for task_id, fact in workspace.facts.items():
        if fact.task.status == "done":
            if f"deliverable:{task_id}" not in workspace.opened:
                errors.append(f"{task_id} is finished, but you did not check its deliverable.")
        elif (fact.days_overdue or fact.due_today or fact.stuck) and task_id not in planned:
            errors.append(f"{task_id} is overdue, due today or stuck, but the plan skips it.")
    return errors
