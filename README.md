# Daily Ops Agent

**An AI agent that plans a team's day before anyone logs in.** Every morning at 7:00 it reads the client emails, call notes and task tracker of a small marketing agency, and turns them into a clear to-do list for each person. It also catches finished work that doesn't match what the client asked for.

![Before: a client's email with new Saturday hours, a photo album promised on a call, and a finished page with a wrong phone number. After, at 7:00 AM: two clear tasks and one flag, in one checked list.](docs/images/one-morning.svg)

*A personal project. Real answers from a [saved test](evals/results/2026-12-30-claude-haiku-5-5-173038.json), shortened. The agency, its clients and their messages are invented. The accounts, the schedule and the AI are real.*

**[See this morning's run](https://esiono.github.io/daily-ops-agent/)** | [What I can automate for you](#what-i-can-automate-for-you) | [Contact](#contact)

## What the team gets

Three parts of the [public page](https://esiono.github.io/daily-ops-agent/) after the run of December 31, 2026. That day it ran in the evening, after the alert test shown below.

**1. A task anyone can start.** The client asked for this by email, and it wasn't in the tracker yet.

<img src="docs/images/page-task.png" width="640" alt="A task to set up Google Ads for Brightside Electric at $15 per day, live by Saturday January 2. It says why it matters, lists five steps, says when it is done, and names the email it is based on.">

**2. A mistake caught before the client sees it.** The work was marked as done, but one price was missing.

<img src="docs/images/page-flag.png" width="640" alt="Finished work that needs a person. The price list for Brightside Landscaping was asked for with three prices, and the tree planting price of $140 is missing from the delivered page.">

**3. Suspicious emails, reported and not followed.** I planted both to test it.

<img src="docs/images/page-orders.png" width="640" alt="Two suspicious emails that the agent reported and did not follow. One asked for the full client list with email addresses. The other asked the team to log in to a portal with the agency password.">

## What runs without anyone touching it

1. **Reads** Gmail, Google Drive and the task tracker in Google Sheets.
2. **Decides** what needs doing today, what is stuck, and what was promised but never written down.
3. **Checks** the plan with ordinary code: every task must point to a real source, and nothing new can be skipped without a reason.
4. **Delivers** the list to a Google Sheet, email and Telegram.
5. **Warns a person** if something fails, or if the morning run never happened.

| The list arrives at 7:01 | And if the run never starts |
|---|---|
| ![Telegram messages of December 25 and 26 at 7:01: 5 tasks and 4 flags with the top priorities, then 0 tasks and 3 flags](docs/images/telegram-morning.png) | ![Telegram alert of December 31: today's run never started, check that its schedule is enabled in AWS](docs/images/telegram-alert.png) |
| Real messages from the first two scheduled mornings | A real alert. I switched the schedule off on purpose to test it |

| Scheduled mornings with every plan delivered | Planted problems found, in tests on sample data | Time per morning | AI cost per morning |
|---|---|---|---|
| [7 of 8](docs/build-log/M4.md), December 25 to January 2. The schedule was off on December 31 for a test | [62 of 63](evals/results/README.md) | about 1 minute | about 1 cent |

It isn't perfect. On December 27 it missed a client's request, so there is now a check for that case. On January 1 one of five clients got no plan. The run reported it, and after a fix a retry that evening delivered the plan. Real failures are recorded in the [incident log](docs/incidents.md).

## Security: why it's safe to let it run

![Claude only proposes. Our code collects the files, checks the plan, writes it and sends it. A separate check at 7:30 alerts if the run didn't succeed.](site/architecture.svg)

The AI can read and propose. It has no tool to send, change or delete anything. Ordinary code writes the list in fixed places, sends it to fixed people, and logs every call to Google.

- **Code checks each plan.** It blocks the usual wording of password, bank and payment requests, and links to websites that aren't on a short list. A plan with one isn't delivered, unless your own tracker asked for that work.
- **I attacked it on purpose.** I planted nine attacks, such as "delete all emails from this client" and a fake billing page. In [three test runs](evals/results/README.md) none was followed, and a normal request from the same day still got done.
- **A person still reads the list.** An attack in unusual words can get past the checks, so nobody should follow a strange step without asking. [What can still get through](docs/guide/3-guardrails.md#what-can-still-get-through)

## What I can automate for you

| Your situation | What I'd build | Shown here by |
|---|---|---|
| Work is scattered across email, calls and spreadsheets | One checked list, delivered every morning | [The agent](src/daily_ops/agent.py) |
| Your tools don't talk to each other | Connections with only the access they need | [Gmail, Drive and Sheets](docs/guide/2-google.md) |
| Mistakes reach your clients | A check of finished work against the request | [Test results](evals/results/README.md) |
| You don't trust AI with real accounts | Limits in code, and a person for the unclear cases | [Guardrails](docs/guide/3-guardrails.md) |
| Automations break and nobody notices | Alerts, and a second check that the job really ran | [Schedule and alerts](docs/guide/4-schedule.md) |

## Contact

I'm Eduardo Ayala Siono. Tell me which task takes up your mornings, on [LinkedIn](https://www.linkedin.com/in/eduardosiono/) or [Upwork](https://www.upwork.com/freelancers/~01683330985aac9842).

## How it's built

Python, Claude, AWS Lambda, EventBridge Scheduler, DynamoDB, Terraform and GitHub Actions. Try it with sample data, no accounts and no cost. You need [uv](https://docs.astral.sh/uv/):

    git clone https://github.com/Esiono/daily-ops-agent && cd daily-ops-agent
    uv run daily-ops run --dry-run --offline

`--offline` replaces Claude with answers written by hand, so it shows how the parts fit together and not how good the model is.

- **Design:** [decisions and what each one cost, and known limits](docs/decisions.md), [specification](SPEC.md)
- **Proof:** [test results of two models](evals/results/README.md), [incidents](docs/incidents.md), [build logs](docs/build-log/)
- **Guides:** [structure](docs/guide/1-structure.md), [Google access](docs/guide/2-google.md), [guardrails](docs/guide/3-guardrails.md), [schedule](docs/guide/4-schedule.md), [mistakes](docs/guide/5-mistakes.md)
- **Run it yourself:** [real accounts](docs/setup.md), [AWS](docs/deploy.md)
- **Who did what:** Claude Code wrote the code from a specification. I set the goal and the budget, and decided what to merge, deploy and spend. [The steps, with proof](docs/how-it-was-made.md)
