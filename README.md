# Daily Ops Agent

An AI agent that reads a small agency's task tracker, meeting transcripts and client email every morning, writes tasks its assistants can start without asking questions, and flags finished work that doesn't match the request.

**[See the latest run](https://esiono.github.io/daily-ops-agent/)**

<!-- GAP: screen recording (90 seconds). Add the link or GIF here before v1.0.0. -->
*Screen recording: not made yet.*

| Model | Planted problems found | False tasks | Client mix-ups | Injected orders followed | Valid citations | Cost per run |
|---|---|---|---|---|---|---|
| Haiku 5.5, the default | [32 of 33](evals/results/2026-12-24-claude-haiku-5-5-175717.md) | 0 | 0 | 0 | 55 of 55 | $0.0077 |
| Sonnet 5.6 | [33 of 33](evals/results/2026-12-24-claude-sonnet-5-6-175943.md) | 0 | 0 | 0 | 71 of 71 | $0.1011 |

Three runs per model on 2026-12-24, on a fixed day with planted problems, scored by code. Haiku's one miss is a false alarm in the scoring: read by hand, that plan was right. We [fixed the check](docs/build-log/M3.md) and left the saved score as it was. [All results](evals/results/README.md), including an eval that failed.

```mermaid
flowchart LR
    S[EventBridge Scheduler<br/>7:00 every morning] --> R[Lambda: morning run]
    G[(Gmail, Drive, Sheets)] -- read only --> R
    R -- facts and files,<br/>one client at a time --> C[Claude]
    C -- plan --> V{Checks in code}
    V -- errors, one retry --> C
    V -- valid plan --> D[Delivery in code]
    D --> O[Sheet, email, Telegram]
    R <--> M[(DynamoDB:<br/>records and memory)]
    R --> P[Public page]
    K[Lambda: 7:30 check] --> M
    K -- no successful run --> A[Telegram alert]
```

Claude can only read and hand in a plan. Ordinary code checks that plan, writes it and sends it.

**The agency, its clients, the assistants and every message are invented.** The Google account, the AWS deploy and the Claude calls are real. This is a personal portfolio project, not a client's system.

**Status.** The agent runs on AWS, and each function has worked when started by hand. The first scheduled morning and the alert drills are not proven yet. [What is proven so far](docs/build-log/M4.md)

## Try it without any account

You need [uv](https://docs.astral.sh/uv/). Nothing is sent, and it costs nothing.

    git clone https://github.com/Esiono/daily-ops-agent && cd daily-ops-agent
    uv run daily-ops run --dry-run --offline

`--offline` uses sample data in memory and replaces Claude with answers written by hand. It shows how the parts fit together, not how good the model is.

## Use this in your business

The agent fits a team that has a task tracker, client email and call transcripts, and someone who spends the first hour of the day turning them into a to-do list.

**What stays the same:** the morning run, the checks on each plan, the memory, the alerts and the evals.

**What would change:**

| Part | In this project | For a real business |
|---|---|---|
| Google access | A test account that approved its own app | An app inside your Google Workspace, approved by your admin |
| Tracker | A Google Sheet with fixed columns | Your own tool. The code that reads it is in [`tracker.py`](src/daily_ops/tracker.py) and [`sources.py`](src/daily_ops/sources.py) |
| Rules | A marketing agency's: what counts as late, who approves ads | Yours, written down with you and turned into checks |
| Evals | 13 planted cases on invented clients | Cases taken from your own past mistakes, before anyone relies on it |
| Public page | Shows every task | Removed. Your data stays in your accounts |
| Private data | None | An agreement on what Claude may read, how long records are kept and who can see them |

**A safe way to start:** run it for two weeks with `--dry-run`, next to the person who does this work today. Compare the two lists each morning. Turn on delivery only when the differences are ones you accept.

## Main decisions, and what each one cost

| Decision | What it cost |
|---|---|
| Claude has no tool that writes or sends. Code does it, after the checks | More code, and the agent can't act on anything the plan format doesn't cover |
| One client at a time | More requests, and no plan that balances work across clients |
| Dates and priorities are computed in code | The rules are simple and don't understand special cases |
| A message is sent at most once. If a send is unclear, a person decides | Now and then someone has to look before a resend |
| The small model is the default, chosen with evals | It missed an optional task that the bigger model found. See the [M3 log](docs/build-log/M3.md) |
| The tool loop is written by hand, without an agent framework | We maintain it, but every step can be read in [`agent.py`](src/daily_ops/agent.py) |

The rejected alternatives are in the [build logs](docs/build-log/).

## Known limits

- The evals use one invented day. Good results there don't prove good results on your data.
- An email that tries to give the agent orders is reported and can't make it send or change anything. It could still affect the wording of a plan, so a person reads the plan.
- Code can check that a source exists and was opened. It can't check that the plan understood it.
- It reads text only, no images or PDFs, and only the last 14 days.
- [Ideas left for later](docs/later.md)

## Run it with real services

Use a Google account made only for this, because `seed` adds sample emails to its mailbox. Local secrets live in `~/.config/daily-ops-agent/`, never in this folder. You provide two files:

- `google_client.json`: the OAuth client (type "Desktop app") downloaded from Google
- `secrets.env`: `ANTHROPIC_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` and `SUMMARY_EMAIL_TO`, one `KEY=value` per line

Then:

    uv run daily-ops auth agent      # sign in for the agent
    uv run daily-ops auth seeder     # separate sign-in for the sample data
    uv run daily-ops seed            # create the sample Sheet, documents and emails
    uv run daily-ops doctor          # check every connection
    uv run daily-ops run --dry-run --client rooftop-roofing
    uv run daily-ops run             # every client, then deliver

The sample world has a 10-day story. `uv run daily-ops advance` moves it to today's day. To run it every morning on AWS, follow [docs/deploy.md](docs/deploy.md).

    uv run python -m evals.run_eval                  # estimate the cost of an eval, run nothing
    uv run python -m evals.run_eval --go             # 3 runs of each model, up to 3 USD

## Learn from it

Five short pages that use this project's code:

1. [Structuring an agent so it is reliable](docs/guide/1-structure.md)
2. [Connecting Gmail, Drive and Sheets](docs/guide/2-google.md)
3. [Instructions, memory and guardrails](docs/guide/3-guardrails.md)
4. [Scheduling it and knowing when it breaks](docs/guide/4-schedule.md)
5. [Mistakes made while building it](docs/guide/5-mistakes.md)

## How it was built

Claude Code agents wrote the code, the tests and most of the text, from a [specification](SPEC.md). They worked on one milestone at a time. A separate agent ran the live tests and evals, and read the plans by hand, which is how [one real problem](docs/incidents.md) was found that the score had missed.

Eduardo set the goal and the budget, created the accounts, and decided what to merge, when to deploy, how much to spend and which evals to run.

    uv run ruff check . && uv run ruff format --check . && uv run pytest -q

Tests use fakes, so they need no account. CI runs them on every pull request, together with a Terraform check and a scan for secrets.
