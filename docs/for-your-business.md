# Use this in your business

The agent fits a team that has a task tracker, client email and call transcripts, and someone who spends the first hour of the day turning them into a to-do list.

**What stays the same:** the morning run, the checks on each plan, the memory, the alerts and the evals.

**What would change:**

| Part | In this project | For a real business |
|---|---|---|
| Google access | A test account that approved its own app | An app inside your Google Workspace, approved by your admin |
| Tracker | A Google Sheet with fixed columns | Your own tool. The code that reads it is in [`tracker.py`](../src/daily_ops/tracker.py) and [`sources.py`](../src/daily_ops/sources.py) |
| Rules | A marketing agency's: what counts as late, who approves ads | Yours, written down with you and turned into checks |
| Evals | 22 planted cases on invented clients | Cases taken from your own past mistakes, before anyone relies on it |
| Public page | Shows every task | Removed. Your data stays in your accounts |
| Private data | None | An agreement on what Claude may read, how long records are kept and who can see them |

**A safe way to start:** run it for two weeks with `--dry-run`, next to the person who does this work today. Compare the two lists each morning. Turn on delivery only when the differences are ones you accept.
