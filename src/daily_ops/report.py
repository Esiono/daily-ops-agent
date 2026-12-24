"""Print a client's plan for a person."""

from daily_ops.agent import ClientResult


def render(result: ClientResult, client_name: str) -> str:
    lines = [f"{client_name}: {result.status}"]
    if result.reason:
        lines.append(f"  Reason: {result.reason}")
    if result.plan:
        lines += render_plan(result.plan, result.priorities)
    lines += [f"  Warning: {warning}" for warning in result.warnings]
    lines.append("")
    lines.append(
        f"{result.model}: {result.requests} requests, {result.tool_calls} tool calls, "
        f"{result.tokens} tokens, ${result.cost_usd:.4f}, {result.seconds} s"
    )
    return "\n".join(lines)


def render_plan(plan, priorities: list[str]) -> list[str]:
    lines = []
    for number, (task, priority) in enumerate(zip(plan.tasks, priorities, strict=True), start=1):
        lines += [
            "",
            f"Task {number}: {task.title}",
            f"  {task.category}, {priority} priority, for {task.assignee}"
            + (f", tracker {task.task_id}" if task.task_id else ", not in the tracker"),
            f"  Why today: {task.why_today}",
            *[f"  {step_number}. {step}" for step_number, step in enumerate(task.steps, start=1)],
            f"  Done when: {task.done_when}",
            f"  Sources: {', '.join(task.source_ids)}",
        ]
    for flag in plan.flags:
        lines += [
            "",
            f"Flag on {flag.task_id}: {flag.verdict}",
            f"  Asked: {flag.asked}",
            f"  Delivered: {flag.delivered}",
            f"  Difference: {flag.difference}",
            f"  Sources: {', '.join(flag.source_ids)}",
        ]
    for question in plan.questions:
        lines += [
            "",
            f"Question for {question.ask}: {question.question}",
            f"  Why: {question.why}",
            f"  Sources: {', '.join(question.source_ids)}",
        ]
    for promise in plan.commitments:
        due = promise.due or "no date"
        lines += ["", f"Promise to remember: {promise.what} ({promise.who}, {due})"]
    for item in plan.closed:
        lines += ["", f"Closed {item.memory_id}: {item.reason}"]
    for item in plan.suspicious_content:
        lines += ["", f"Suspicious text in {item.source_id}: {item.what_it_asked}"]
    if not (plan.tasks or plan.flags or plan.questions):
        lines += ["", "Nothing to do today."]
    return lines
