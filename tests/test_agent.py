from decimal import Decimal
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from daily_ops.agent import plan_client
from daily_ops.config import ConfigError
from daily_ops.costs import RunBudget, request_cost
from daily_ops.google_mcp import GoogleDown
from seeder.offline import ROOFTOP_READS, ScriptedClaude, rooftop_plan


def submit(**changes):
    return [("submit_plan", {**rooftop_plan(), **changes})]


def usage(input_tokens=0, output_tokens=0, written=0, read=0):
    return SimpleNamespace(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_creation_input_tokens=written,
        cache_read_input_tokens=read,
    )


def test_a_good_plan_is_accepted(workspace, settings, budget):
    claude = ScriptedClaude([ROOFTOP_READS, submit()])
    result = plan_client(claude, workspace(), settings, budget, "sonnet")
    assert result.status == "ok"
    assert [task.task_id for task in result.plan.tasks] == ["T-301", "T-302", None]
    assert result.tool_calls == 4
    # Every tool call got exactly one answer, in one message.
    answers = claude.requests[1]["messages"][-1]["content"]
    assert [a["tool_use_id"] for a in answers] == [f"call-1-{n}" for n in range(4)]


def test_an_invalid_plan_gets_one_repair_with_the_exact_errors(workspace, settings, budget):
    claude = ScriptedClaude([ROOFTOP_READS, submit(tasks=[]), submit()])
    result = plan_client(claude, workspace(), settings, budget, "sonnet")
    assert result.status == "ok"
    answer = claude.requests[2]["messages"][-1]["content"][0]
    assert answer["is_error"] and "T-301 is overdue" in answer["content"]


def test_a_second_invalid_plan_goes_to_a_person(workspace, settings, budget):
    claude = ScriptedClaude([ROOFTOP_READS, submit(tasks=[]), submit(tasks=[])])
    result = plan_client(claude, workspace(), settings, budget, "sonnet")
    assert (result.status, result.plan) == ("needs human review", None)
    assert "still invalid after one repair" in result.reason


def test_a_text_answer_gets_one_reminder(workspace, settings, budget):
    claude = ScriptedClaude([[], ROOFTOP_READS, submit()])
    assert plan_client(claude, workspace(), settings, budget, "sonnet").status == "ok"
    claude = ScriptedClaude([[], []])
    result = plan_client(claude, workspace(), settings, budget, "sonnet")
    assert "in text" in result.reason


@pytest.mark.parametrize("reason", ["max_tokens", "refusal", "schema_enforcement_failed"])
def test_a_reply_that_stopped_early_is_never_used(workspace, settings, budget, reason):
    class Cut(ScriptedClaude):
        def create(self, **request):
            reply = super().create(**request)
            reply.stop_reason = reason
            return reply

    rooftop = workspace()
    claude = Cut([ROOFTOP_READS, ROOFTOP_READS])
    result = plan_client(claude, rooftop, settings, budget, "sonnet")
    assert reason in result.reason
    assert rooftop.opened == []
    assert result.requests == (2 if reason == "schema_enforcement_failed" else 1)


def test_the_tool_call_limit_stops_the_client(workspace, settings, budget):
    settings["limits"]["tool_calls_per_client"] = 3
    result = plan_client(ScriptedClaude([ROOFTOP_READS]), workspace(), settings, budget, "sonnet")
    assert result.reason == "LimitReached: this client used 3 tool calls"


def test_the_token_limit_stops_the_client(workspace, settings, budget):
    class Hungry(ScriptedClaude):
        def create(self, **request):
            reply = super().create(**request)
            reply.usage = usage(input_tokens=400_000)
            return reply

    result = plan_client(Hungry([ROOFTOP_READS, submit()]), workspace(), settings, budget, "haiku")
    assert result.reason == "LimitReached: this client used 400000 tokens"


def test_the_spending_limit_stops_the_run_before_the_next_request(workspace, settings):
    spent = RunBudget(Decimal("0.75"), spent_usd=Decimal("0.75"))
    claude = ScriptedClaude([])
    result = plan_client(claude, workspace(), settings, spent, "sonnet")
    assert "limit of 0.75 USD" in result.reason
    assert claude.requests == []


def failing_claude(status):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    kind = {401: anthropic.AuthenticationError, 500: anthropic.InternalServerError}[status]
    error = kind("failed", response=httpx2.Response(status, request=request), body=None)

    def create(**_):
        raise error

    return SimpleNamespace(messages=SimpleNamespace(create=create))


def test_a_claude_outage_is_reported_for_this_client(workspace, settings, budget):
    result = plan_client(failing_claude(500), workspace(), settings, budget, "sonnet")
    assert "InternalServerError" in result.reason


def test_a_rejected_api_key_stops_the_run_with_the_fix(workspace, settings, budget):
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        plan_client(failing_claude(401), workspace(), settings, budget, "sonnet")


def test_a_google_outage_does_not_become_a_flag(workspace, settings, budget):
    rooftop = workspace()

    def down(*_):
        raise GoogleDown("503")

    rooftop.sources.read_deliverable = down
    result = plan_client(ScriptedClaude([ROOFTOP_READS]), rooftop, settings, budget, "sonnet")
    assert result.status == "needs human review"
    assert "GoogleDown" in result.reason


def test_cost_uses_each_token_price(settings):
    million = 1_000_000
    prices = settings["models"]["sonnet"]
    cost = request_cost(usage(million, million, million, million), prices)
    assert cost == Decimal("2") + Decimal("10") + Decimal("2.5") + Decimal("0.1")


def test_long_haiku_prompts_pay_the_long_price(settings):
    haiku = settings["models"]["haiku"]
    assert request_cost(usage(input_tokens=100_000), haiku) == Decimal("0.01")
    assert request_cost(usage(input_tokens=1, read=100_000), haiku) == Decimal("0.0050005")
