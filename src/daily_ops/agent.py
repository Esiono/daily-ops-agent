"""The agent loop: ask Claude, run the tools it asks for, repeat until it hands in a valid plan."""

import time
from dataclasses import dataclass, field
from decimal import Decimal

import anthropic
from pydantic import ValidationError

from daily_ops.config import ConfigError
from daily_ops.costs import LimitReached, RunBudget, request_cost
from daily_ops.google_mcp import GoogleError
from daily_ops.memory import open_since
from daily_ops.plan import Plan
from daily_ops.priority import priorities
from daily_ops.prompt import NO_TOOL_CALL, SYSTEM, first_message
from daily_ops.tools import READ_TOOLS, SUBMIT_TOOL, ClientWorkspace
from daily_ops.validate import remove_outside_places, validate

MAX_SUBMISSIONS = 2  # the first plan and one repair
API_ERROR = "Claude API error"  # starts the reason when the API failed, not Claude's work


class AgentFailed(Exception):
    """Claude did not produce a usable plan. A person reviews this client."""


@dataclass
class ClientResult:
    client_id: str
    model: str
    status: str = "needs human review"  # or "ok"
    reason: str = ""  # why it needs review
    plan: Plan | None = None
    open_since: list[str] = field(default_factory=list)  # one date per planned task
    priorities: list[str] = field(default_factory=list)  # one per planned task
    warnings: list[str] = field(default_factory=list)
    trace: list[dict] = field(default_factory=list)  # what the agent did, in order
    requests: int = 0
    tool_calls: int = 0
    tokens: int = 0
    cost_usd: Decimal = Decimal(0)
    seconds: float = 0


def plan_client(claude, workspace: ClientWorkspace, settings: dict, budget: RunBudget, model: str):
    """Plan one client. Problems with this client end up in the result, not as exceptions."""
    started = time.monotonic()
    result = ClientResult(workspace.client.id, settings["models"][model]["id"])
    try:
        result.plan = run_loop(claude, workspace, settings, budget, model, result)
        result.open_since = open_since(workspace.memory, result.plan, workspace.today)
        result.priorities = priorities(result.plan, workspace)
        result.status = "ok"
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
        # Every other client would fail the same way, so this one does stop the run.
        raise ConfigError(
            "Claude rejected the API key. Check ANTHROPIC_API_KEY in secrets.env."
        ) from error
    except anthropic.APIError as error:
        result.reason = f"{API_ERROR}: {type(error).__name__}: {error}"
    except (LimitReached, AgentFailed, GoogleError) as error:
        result.reason = f"{type(error).__name__}: {error}"
    result.seconds = round(time.monotonic() - started, 1)
    return result


def run_loop(claude, workspace, settings, budget, model, result) -> Plan:
    messages = [{"role": "user", "content": first_message(workspace)}]
    submissions = 0
    reminded = False
    while True:
        reply = ask_claude(claude, messages, settings, budget, model, result)
        # Send the reply back unchanged, thinking included, or the next request is refused.
        messages.append({"role": "assistant", "content": reply.content})
        calls = [block for block in reply.content if block.type == "tool_use"]
        if not calls:
            if reminded:
                raise AgentFailed("Claude answered in text instead of handing in a plan")
            reminded = True
            messages.append({"role": "user", "content": NO_TOOL_CALL})
            continue

        answers = []
        # Reads run first, so a plan handed in alongside them is checked against them too.
        for call in sorted(calls, key=lambda block: block.name == "submit_plan"):
            if call.name == "submit_plan":
                submissions += 1
                plan, errors = check_plan(call.input, workspace)
                result.trace.append({"submit_plan": submissions, "errors": errors})
                if not errors:
                    return plan
                if submissions == MAX_SUBMISSIONS:
                    raise AgentFailed("the plan was still invalid after one repair: " + errors[0])
                text, is_error = "Fix these and submit again:\n- " + "\n- ".join(errors), True
            else:
                text, is_error = run_read_tool(call, workspace, settings, result)
            answers.append(
                {
                    "type": "tool_result",
                    "tool_use_id": call.id,
                    "content": text,
                    "is_error": is_error,
                }
            )
        messages.append({"role": "user", "content": answers})


def request_options(settings: dict, model: str) -> dict:
    """What every request has in common. doctor sends the same, so it catches a refused format."""
    return {
        "model": settings["models"][model]["id"],
        "max_tokens": settings["model"]["max_tokens"],
        "output_config": {"effort": settings["model"]["effort"]},
        "cache_control": {"type": "ephemeral"},  # earlier turns are re-read at the cache price
        "system": SYSTEM,
        "tools": [*READ_TOOLS, SUBMIT_TOOL],
    }


def ask_claude(claude, messages, settings, budget, model, result):
    """Send one request, count what it used, and return only a reply that is safe to act on."""
    budget.check()
    if result.tokens >= settings["limits"]["tokens_per_client"]:
        raise LimitReached(f"this client used {result.tokens} tokens")
    reply = claude.messages.create(**request_options(settings, model), messages=messages)
    usage = reply.usage
    cost = request_cost(usage, settings["models"][model])
    budget.spent_usd += cost
    result.cost_usd += cost
    result.requests += 1
    result.tokens += (
        usage.input_tokens
        + usage.output_tokens
        + (usage.cache_creation_input_tokens or 0)
        + (usage.cache_read_input_tokens or 0)
    )
    # Any other reason (cut off, refused) can hold half a tool call, so nothing in it runs.
    if reply.stop_reason not in ("tool_use", "end_turn"):
        raise AgentFailed(f"Claude stopped early: {reply.stop_reason}")
    return reply


def run_read_tool(call, workspace, settings, result) -> tuple[str, bool]:
    result.tool_calls += 1
    if result.tool_calls > settings["limits"]["tool_calls_per_client"]:
        raise LimitReached(f"this client used {result.tool_calls - 1} tool calls")
    text, is_error = workspace.run_tool(call.name, call.input)
    result.trace.append({"tool": call.name, "input": call.input, "error": text if is_error else ""})
    if is_error and call.name != "read_deliverable":  # a bad deliverable becomes a flag instead
        result.warnings.append(f"{call.name} {call.input}: {text}")
    return text, is_error


def check_plan(data: dict, workspace: ClientWorkspace) -> tuple[Plan | None, list[str]]:
    try:
        # Haiku sometimes adds a field, like "notes". Nobody would read it, so it is dropped.
        plan = Plan.model_validate(data, extra="ignore")
    except ValidationError as error:
        return None, [
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors()
        ]
    remove_outside_places(plan, workspace)
    return plan, validate(plan, workspace)
