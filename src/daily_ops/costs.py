"""What each Claude request costs, and the limits that stop a run."""

from dataclasses import dataclass
from decimal import Decimal


class LimitReached(Exception):
    """A tool, token or spending limit was hit. The client is reported, not retried."""


def request_cost(usage, prices: dict) -> Decimal:
    """Cost in USD of one request, from the usage numbers in the API's reply."""
    written = usage.cache_creation_input_tokens or 0
    read = usage.cache_read_input_tokens or 0
    prompt = usage.input_tokens + written + read
    # Haiku charges more for the whole request once the prompt is long.
    is_long = prompt > prices.get("long_prompt_tokens", float("inf"))
    price = {
        name: Decimal(prices[("long_" if is_long else "") + name])
        for name in ("input", "output", "cache_write", "cache_read")
    }
    return (
        usage.input_tokens * price["input"]
        + written * price["cache_write"]
        + read * price["cache_read"]
        + usage.output_tokens * price["output"]
    ) / 1_000_000


@dataclass
class RunBudget:
    """Shared by every client in a run. Checked before each request."""

    limit_usd: Decimal
    spent_usd: Decimal = Decimal(0)

    def check(self) -> None:
        if self.spent_usd >= self.limit_usd:
            raise LimitReached(f"the run reached its limit of {self.limit_usd} USD")
