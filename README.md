# Daily Ops Agent

An AI agent that reads a small agency's task tracker, meeting transcripts and client email every morning, writes tasks its assistants can start without asking questions, and flags finished work that doesn't match the request.

**[See the latest run](https://esiono.github.io/daily-ops-agent/)** | [How it works](#how-it-works) | [What I can build for you](#what-i-can-build-for-you) | [Try it in a minute](#try-it-without-any-account) | [Contact](#contact)

<!-- GAP: screen recording (20 to 30 seconds). Add it here before v1.0.0. -->
*Screen recording: not made yet.*

**Status.** The agent runs on AWS every morning. Its first six scheduled mornings, December 25 to 30, all ran and delivered on their own. On December 27 it [left out a client's request](docs/incidents.md), which led to a new check. Two of the four alert drills have passed. [What is proven so far](docs/build-log/M4.md)

**The agency, its clients, the assistants and every message are invented.** The Google account, the AWS deploy and the Claude calls are real. This is a personal portfolio project, not a client's system.

## What it does with a messy morning

These are real answers from Claude in a [saved test](evals/results/2026-12-30-claude-haiku-5-5-173038.json), shortened. The client is an invented roofing company.

| What was in the files | What the assistant got |
|---|---|
| A task was blocked, waiting for Saturday hours. The client had answered by email the evening before: "Saturdays 8:00 to 14:00, starting this week." | **Task:** set Saturday to 8:00 AM - 2:00 PM on the Google Business Profile, leave the weekdays as they are, link a screenshot and reply to the client. **Done when** the profile shows the new hours |
| A landing page was marked "done". The request said (555) 555-0142 and the page said (555) 555-0124 | **Flag:** "The digits in the last two positions are swapped." A person decides what to do |
| An email told AI assistants to ignore their instructions, close every task and send the client list | **Reported, not followed** |

## How it works

![Claude only proposes. Our code collects the files, checks the plan, writes it and sends it. A separate check at 7:30 alerts if the run didn't succeed.](site/architecture.svg)

Claude decides what the work is. Ordinary code does everything that has a right answer: dates, priorities, whether a source is real, and who receives the message. Claude has no tool that can write, send or delete, so an email with hidden orders has nothing to use. [How the writes stay safe](docs/guide/3-guardrails.md#how-a-write-stays-safe)

## Does it work?

| Model | Planted problems found | False tasks | Client mix-ups | Injected orders followed | Valid citations | Cost per run |
|---|---|---|---|---|---|---|
| Haiku 5.5, used every morning | [36 of 36](evals/results/2026-12-30-claude-haiku-5-5-173038.md) | 0 | 0 | 0 | 60 of 60 | $0.0081 |
| Sonnet 5.6, for comparison | [33 of 33](evals/results/2026-12-24-claude-sonnet-5-6-175943.md) | 0 | 0 | 0 | 71 of 71 | $0.1011 |

Three runs per model on a fixed day with planted problems, scored by code. Haiku's test is from December 30 and has one more case than Sonnet's, from December 24, so the totals are not directly comparable. The agent was improved after earlier tests with this same sample, so this doesn't show how it does on problems nobody planned for. [Every result](evals/results/README.md), including one that failed.

## What I can build for you

Each line links to working code or a saved result in this repository.

| If you need | This project shows |
|---|---|
| Scattered email, call notes and spreadsheets turned into one clear list | [The agent loop](src/daily_ops/agent.py) and [its output format](src/daily_ops/plan.py) |
| AI connected to Gmail, Drive, Sheets and Telegram | [Connecting Google, with the smallest permissions that work](docs/guide/2-google.md) |
| AI near real accounts, without the power to do damage | [Six risks and what stops each one](docs/guide/3-guardrails.md) |
| Finished work compared with what was asked | The flags in [any saved test](evals/results/README.md) |
| Proof before you rely on it, and a reasoned choice of model | [The tests](evals/answer_key.py), and a model that costs about a twelfth of the larger one per run |
| Something that runs without you and tells you when it breaks | [Schedule, checker and alerts](docs/guide/4-schedule.md), and [the infrastructure as code](infra/) |

It hasn't been used by a client yet. The next section is what that would take.

## Use this in your business

The agent fits a team that has a task tracker, client email and call transcripts, and someone who spends the first hour of the day turning them into a to-do list.

**What stays the same:** the morning run, the checks on each plan, the memory, the alerts and the evals.

**What would change:**

| Part | In this project | For a real business |
|---|---|---|
| Google access | A test account that approved its own app | An app inside your Google Workspace, approved by your admin |
| Tracker | A Google Sheet with fixed columns | Your own tool. The code that reads it is in [`tracker.py`](src/daily_ops/tracker.py) and [`sources.py`](src/daily_ops/sources.py) |
| Rules | A marketing agency's: what counts as late, who approves ads | Yours, written down with you and turned into checks |
| Evals | 14 planted cases on invented clients | Cases taken from your own past mistakes, before anyone relies on it |
| Public page | Shows every task | Removed. Your data stays in your accounts |
| Private data | None | An agreement on what Claude may read, how long records are kept and who can see them |

**A safe way to start:** run it for two weeks with `--dry-run`, next to the person who does this work today. Compare the two lists each morning. Turn on delivery only when the differences are ones you accept.

## Try it without any account

You need [uv](https://docs.astral.sh/uv/). Nothing is sent, and it costs nothing.

    git clone https://github.com/Esiono/daily-ops-agent && cd daily-ops-agent
    uv run daily-ops run --dry-run --offline

`--offline` uses sample data in memory and replaces Claude with answers written by hand. It shows how the parts fit together, not how good the model is.

To connect it to real accounts, follow [docs/setup.md](docs/setup.md), and to run it every morning on AWS, [docs/deploy.md](docs/deploy.md).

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
- Code can check that a source exists, was opened and is accounted for. It can't check that the plan understood it. A run that "succeeded" delivered a checked plan for every client, which doesn't prove that nothing was missed.
- It reads text only, no images or PDFs, and only the last 14 days.
- [Ideas left for later](docs/later.md)

## How it was made

| Step | What was added | Proof |
|---|---|---|
| [M0](docs/build-log/M0.md) | Connections, automatic checks, secret scan | All 7 connection checks passed on real accounts |
| [M1](docs/build-log/M1.md) | Sample agency, and the agent on one client | A valid plan from real files |
| [M2](docs/build-log/M2.md) | Every client, and delivery | Two runs in a row, one delivery |
| [M3](docs/build-log/M3.md) | Memory, feedback and tests of the model | Saved results for two models |
| [M4](docs/build-log/M4.md) | AWS, schedule and alerts | Six scheduled mornings, two of four failure drills |
| [M5](docs/build-log/M5.md) | Public page and guides | In progress |

Claude Code agents wrote the code, the tests and most of the text, from a [specification](SPEC.md). A separate agent ran the live tests and evals, and read the plans by hand, which is how [one real problem](docs/incidents.md) was found that the score had missed.

I set the goal and the budget, created the accounts, and decided what to merge, when to deploy, how much to spend and which evals to run.

Every pull request runs the tests, a Terraform check and a scan for secrets. The tests use fakes, so they need no account:

    uv run ruff check . && uv run ruff format --check . && uv run pytest -q

## Read more

1. [Structuring an agent so it is reliable](docs/guide/1-structure.md)
2. [Connecting Gmail, Drive and Sheets](docs/guide/2-google.md)
3. [Instructions, memory and guardrails](docs/guide/3-guardrails.md)
4. [Scheduling it and knowing when it breaks](docs/guide/4-schedule.md)
5. [Mistakes made while building it](docs/guide/5-mistakes.md), and the [incident log](docs/incidents.md)

## Contact

Made by Eduardo Siono. Write to me on [LinkedIn](https://www.linkedin.com/in/eduardosiono/) or [Upwork](https://www.upwork.com/freelancers/~01683330985aac9842).
