# 1. Structuring an agent so it is reliable

The rule in this project: **Claude decides what the work is. Code decides everything that has a right answer.**

| Question | Who answers | Where |
|---|---|---|
| Is this task late? | Code | `facts.py` |
| What does the client's email change? | Claude | `prompt.py` |
| Which task comes first? | Code, from the dates | `priority.py` |
| Is the plan complete, and are its sources real? | Code | `validate.py` |
| Who receives it? | Code, from configuration | `delivery.py` |

## The loop

`run_loop` in [`agent.py`](../../src/daily_ops/agent.py) is the whole agent:

1. Send Claude the client's facts and a list of files it may open.
2. Claude asks to open some. Code opens them and sends back the text.
3. Claude hands in a plan by calling `submit_plan`. That tool changes nothing; it only passes data to our code.
4. Code checks the plan. If something is wrong, Claude gets the exact errors and one more try.

```python
if not errors:
    return plan
if submissions == MAX_SUBMISSIONS:
    raise AgentFailed("the plan was still invalid after one repair: " + errors[0])
```

There is one repair, not ten. If Claude can't fix a plan with the errors in front of it, a person should look.

## Failing in small pieces

Each client gets its own conversation. If one fails, the other four still get their plan, and the summary names the one that failed. A rejected API key does stop the run, because it would fail for every client in the same way.

Every client also has a limit on tool calls and tokens, and the run has a limit in dollars. They are in [`settings.toml`](../../src/daily_ops/settings.toml).

## The alternative

An agent framework gives you a loop, retries and tracing. We wrote the loop because it is about 40 lines and the interesting parts, the checks and the limits, would be ours anyway. With many agents or long jobs that pause and continue, a framework would start to pay for itself.

## For a real client

The first thing to change is `validate.py`. Ask: "What would make you stop trusting this list?" Each answer that code can check becomes a rule.

**Explain it back:** why does the validator return sentences and not just "invalid"?
