"""Everything about dates is computed here, in code. The model never does date arithmetic."""

from dataclasses import dataclass
from datetime import date

from daily_ops.tracker import Task


@dataclass(frozen=True)
class TaskFacts:
    task: Task
    days_overdue: int  # 0 when not overdue
    due_today: bool
    days_since_update: int
    blocked: bool
    stuck: bool  # blocked, or open with no update for too long


def compute_facts(task: Task, today: date, stuck_after_days: int) -> TaskFacts:
    is_open = task.status != "done"
    days_since_update = (today - task.last_update).days
    blocked = task.status == "blocked"
    return TaskFacts(
        task=task,
        days_overdue=max(0, (today - task.due).days) if is_open else 0,
        due_today=is_open and task.due == today,
        days_since_update=days_since_update,
        blocked=blocked,
        stuck=blocked or (is_open and days_since_update >= stuck_after_days),
    )


def client_facts(
    tasks: list[Task], client_id: str, today: date, lookback_days: int, stuck_after_days: int
) -> list[TaskFacts]:
    """Open tasks, plus tasks finished recently enough to check."""
    facts = [
        compute_facts(task, today, stuck_after_days)
        for task in tasks
        if task.client_id == client_id
    ]
    return [
        fact
        for fact in facts
        if fact.task.status != "done" or fact.days_since_update <= lookback_days
    ]
