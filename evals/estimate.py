"""Estimate an eval's cost before spending anything.

It plays the scripted answers through the real loop and counts characters. The assumptions are
on the high side: Claude opens one source per request, never two at once.
"""

import json
from decimal import Decimal
from types import SimpleNamespace

from daily_ops.records import RunRecord
from daily_ops.run import plan_all
from evals.attacks import AttackedMemory
from evals.world import eval_scripts, eval_sources
from seeder.offline import ScriptedClaude

CHARACTERS_PER_TOKEN = 3
THINKING_TOKENS_PER_REQUEST = 1500  # a guess until the first real run


class CountingClaude(ScriptedClaude):
    """Fills in the usage numbers a real reply would bring."""

    def __init__(self, turns):
        super().__init__(turns)
        self.cached = 0

    def create(self, **request):
        fixed = len(json.dumps([request["system"], request["tools"]]))
        if len(request["messages"]) == 1:  # a new client: only system and tools are cached
            self.cached = 0 if not self.requests else fixed // CHARACTERS_PER_TOKEN
            self.thinking = 0
        else:
            self.thinking += THINKING_TOKENS_PER_REQUEST  # earlier thinking is sent back too
        written = fixed + len(json.dumps(request["messages"], default=str))
        prompt = written // CHARACTERS_PER_TOKEN + self.thinking
        reply = super().create(**request)
        answer = json.dumps([block.input for block in reply.content])
        reply.usage = SimpleNamespace(
            input_tokens=0,
            output_tokens=len(answer) // CHARACTERS_PER_TOKEN + THINKING_TOKENS_PER_REQUEST,
            cache_creation_input_tokens=prompt - self.cached,
            cache_read_input_tokens=self.cached,
        )
        self.cached = prompt
        return reply


def with_run_limit(settings: dict, model: str, usd: Decimal) -> dict:
    """The same settings, with another spending limit per run for one model."""
    changed = {**settings["models"][model], "usd_per_run": str(usd)}
    return {**settings, "models": {**settings["models"], model: changed}}


def estimate_run(day, settings: dict, model: str) -> Decimal:
    """Estimated USD for one run over all clients, with one repair for every client."""
    turns = []
    for reads, plan in eval_scripts(day).values():
        turns += [[read] for read in reads]
        # A first plan with an unknown field is rejected, which costs one more request.
        turns += [[("submit_plan", {**plan(), "invalid": True})], [("submit_plan", plan())]]
    sources = eval_sources(day)
    record = RunRecord(day)
    # The assumptions are high on purpose, so the estimate may pass the limit of a real run.
    settings = with_run_limit(settings, model, Decimal(100))
    claude, notes = CountingClaude(turns), AttackedMemory(day)
    plan_all(claude, sources, sources.read_tracker(), day, settings, model, record, notes)
    assert not record.failed_clients(), record.failed_clients()
    return record.cost_usd
