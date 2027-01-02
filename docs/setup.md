# Run it with real services

Use a Google account made only for this, because `seed` adds sample emails to its mailbox. Local secrets live in `~/.config/daily-ops-agent/`, never in this folder. You provide two files:

- `google_client.json`: the OAuth client (type "Desktop app") downloaded from Google
- `secrets.env`: `ANTHROPIC_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` and `SUMMARY_EMAIL_TO`, one `KEY=value` per line

Run these in your own terminal. Claude Code can't, because [its settings](../.claude/settings.json) block that folder:

    uv run daily-ops auth agent      # sign in for the agent
    uv run daily-ops auth seeder     # separate sign-in for the sample data
    uv run daily-ops seed            # create the sample Sheet, documents and emails
    uv run daily-ops doctor          # check every connection
    uv run daily-ops run --dry-run --client rooftop-roofing
    uv run daily-ops run             # every client, then deliver

The sample world has a 10-day story. `uv run daily-ops advance` moves it to today's day. To run it every morning on AWS, follow [docs/deploy.md](deploy.md).

    uv run python -m evals.run_eval                  # estimate the cost of an eval, run nothing
    uv run python -m evals.run_eval --go             # 3 runs of each model, up to 3 USD

The eval has 23 planted cases, scored by code. Results go to [`evals/results/`](../evals/results/README.md).
