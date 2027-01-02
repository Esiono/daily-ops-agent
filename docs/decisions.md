# Main decisions, and what each one cost

| Decision | What it cost |
|---|---|
| Claude has no tool that writes or sends. Code does it, after the checks | More code, and the agent can't act on anything the plan format doesn't cover |
| Work that mentions a password, an outside link or a new bank account is blocked, even if the client really asked | Some real requests become a question first |
| One client at a time | More requests, and no plan that balances work across clients |
| Dates and priorities are computed in code | The rules are simple and don't understand special cases |
| A message is sent at most once. If a send is unclear, a person decides | Now and then someone has to look before a resend |
| The small model is the default, chosen with evals | It missed an optional task that the bigger model found. See the [M3 log](build-log/M3.md) |
| The tool loop is written by hand, without an agent framework | We maintain it, but every step can be read in [`agent.py`](../src/daily_ops/agent.py) |

The rejected alternatives are in the [build logs](build-log/).

## Known limits

- The evals use one invented day. Good results there don't prove good results on your data.
- An email that tries to give the agent orders is reported and can't make it send or change anything. The plan's text is checked for secrets, outside links and sensitive changes, but [an attack in unusual words could still pass](guide/3-guardrails.md), so a person reads the plan.
- Code can check that a source exists, was opened and is accounted for. It can't check that the plan understood it. A run that "succeeded" delivered a checked plan for every client, which doesn't prove that nothing was missed.
- It reads text only, no images or PDFs, and only the last 14 days.
- [Ideas left for later](later.md)
