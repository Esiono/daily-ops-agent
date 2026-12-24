"""Which task to do first. Computed from dates, in code, so the order means the same every day.

high    already late
medium  due today, stuck, or without a date
low     due later

No date counts as today: a client asked for it, and it may have to happen before other work.
"""

from daily_ops.plan import Plan, PlannedTask
from daily_ops.tools import ClientWorkspace

PRIORITIES = ["high", "medium", "low"]


def priority_of(task: PlannedTask, workspace: ClientWorkspace) -> str:
    fact = workspace.facts.get(task.task_id)
    promise = workspace.memory.find(task.memory_id)
    if fact:
        due = fact.task.due
    elif promise and promise.due:
        due = promise.due
    else:
        due = task.due  # new work: the date Claude read in the source
    if due and due < workspace.today:
        return "high"
    if due is None or due == workspace.today or (fact and fact.stuck):
        return "medium"
    return "low"


def priorities(plan: Plan, workspace: ClientWorkspace) -> list[str]:
    """One priority per planned task, in the plan's order."""
    return [priority_of(task, workspace) for task in plan.tasks]
