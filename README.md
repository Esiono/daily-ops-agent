# Daily Ops Agent

A personal portfolio project, in progress. `SPEC.md` has the plan. All data is simulated.

Working today: `uv run daily-ops auth agent` signs in to Google, and `uv run daily-ops doctor` checks every connection.

## Checks

    uv run ruff check . && uv run ruff format --check . && uv run pytest -q
