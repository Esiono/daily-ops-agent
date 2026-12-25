# Daily Ops Agent

An agent that reads a marketing agency's task tracker, meeting transcripts and client email every morning, writes tasks its virtual assistants can start without asking questions, and flags finished work that doesn't match what was asked.

**Status: in progress.** The run for every client and its delivery work on a real test Sheet, mailbox and Telegram chat. The evals compared two Claude models, and Haiku is the default. The agent is deployed on AWS and each function worked when started by hand. The first scheduled morning and the failure drills are still to come. `SPEC.md` has the full plan.

This is a personal portfolio project. The agency, its clients, the assistants, the emails and the transcripts are all invented.

## Try it without any account

    uv sync
    uv run daily-ops run --dry-run --offline

`--offline` keeps the sample data in memory and replaces Claude with a fixed script. It shows how the pieces fit together, not how good the model is.

## Run it with real services

Local secrets live in `~/.config/daily-ops-agent/`, never in this folder. You provide two files:

- `google_client.json`: the OAuth client (type "Desktop app") downloaded from Google
- `secrets.env`: `ANTHROPIC_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` and `SUMMARY_EMAIL_TO`, one `KEY=value` per line

Then:

    uv run daily-ops auth agent      # sign in for the agent
    uv run daily-ops auth seeder     # separate sign-in for the sample data
    uv run daily-ops seed            # create the sample Sheet, documents and emails
    uv run daily-ops doctor          # check every connection
    uv run daily-ops run --dry-run --client rooftop-roofing
    uv run daily-ops run             # every client, then deliver

Use a Google account made only for this. `seed` adds sample emails to its mailbox.

The sample world has a 10-day story. `uv run daily-ops advance` moves it to today's day.

## Run it every morning on AWS

Three Lambda functions, started by EventBridge Scheduler in Tijuana time: 6:30 moves the sample world forward, 7:00 runs the agent, and 7:30 checks that the run succeeded. [docs/deploy.md](docs/deploy.md) has the steps, the cost and the failure drills.

## Evals

    uv run python -m evals.run_eval                  # estimate the cost, run nothing
    uv run python -m evals.run_eval --go             # 3 runs of each model, up to 3 USD

A fixed day with 13 planted cases, scored by code. Results go to `evals/results/`.

## Checks

    uv run ruff check . && uv run ruff format --check . && uv run pytest -q

Tests use fakes, so they need no account and cost nothing.
