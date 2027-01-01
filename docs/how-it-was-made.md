# How it was made

| Step | What was added | Proof |
|---|---|---|
| [M0](build-log/M0.md) | Connections, automatic checks, secret scan | All 7 connection checks passed on real accounts |
| [M1](build-log/M1.md) | Sample agency, and the agent on one client | A valid plan from real files |
| [M2](build-log/M2.md) | Every client, and delivery | Two runs in a row, one delivery |
| [M3](build-log/M3.md) | Memory, feedback and tests of the model | Saved results for two models |
| [M4](build-log/M4.md) | AWS, schedule and alerts | Six scheduled mornings, and all four failure drills sent their alerts |
| [M5](build-log/M5.md) | Public page and guides | In progress |

Claude Code agents wrote the code, the tests and most of the text, from a [specification](../SPEC.md). A separate agent ran the live tests and evals, and read the plans by hand, which is how [one real problem](incidents.md) was found that the score had missed.

I set the goal and the budget, created the accounts, and decided what to merge, when to deploy, how much to spend and which evals to run.

Every pull request runs the tests, a Terraform check and a scan for secrets. The tests use fakes, so they need no account:

    uv run ruff check . && uv run ruff format --check . && uv run pytest -q
