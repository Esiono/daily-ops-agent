# 4. Scheduling it and knowing when it breaks

> The first six scheduled mornings, December 25 to 30, ran on their own and succeeded. The next one, January 1, also ran on its own, but [one of five clients got no plan](../incidents.md) until a retry that evening. January 2, the first morning with the new guardrails, succeeded. All four failure drills have sent their alerts: a disabled Claude key, a removed Google sign-in, a transcript without text and a switched-off schedule. [The build log](../build-log/M4.md) has the current state.

## Three small functions

| Tijuana time | Function | What it does |
|---|---|---|
| 6:30 | `daily-ops-advance` | Adds the next day of sample data |
| 7:00 | `daily-ops-run` | Plans, checks, delivers |
| 7:30 | `daily-ops-check` | Looks for a successful run and alerts if there is none |

EventBridge Scheduler starts them. It accepts `America/Tijuana` as a time zone, so 7:00 stays 7:00 when the clocks change.

Each function has its own AWS role. The agent can't read the seeder's Google sign-in, and the check can only read.

## A job that never started can't report itself

This is why the 7:30 check is separate. There are three ways to hear about a problem:

1. **The run notices.** It sends a Telegram alert with the reason and a link to its log.
2. **The run didn't happen or was cut off.** The check sees no successful record and alerts.
3. **Telegram is the broken part.** The error leaves the function, AWS counts it, and an alarm sends an email.

The public page adds a fourth, for anyone looking: it compares the date of the last run with today's, so it doesn't need the agent to say that the agent stopped.

## What "succeeded" doesn't mean

It means every client got a plan that passed the checks, and everything was delivered. It doesn't mean the plan was complete. On December 27 the run succeeded and still [left out a client's request](5-mistakes.md). No alert can report a mistake that the code can't see, so someone has to read the plans from time to time.

## Starting twice

AWS can start the same schedule twice. Before working, a run writes a lock to DynamoDB, and the database checks and writes in one step. Reading first and writing after would let two runs both see "free".

The lock expires after 16 minutes. Lambda stops any function after 15, so an expired lock has no owner.

If today's run already succeeded, a second one does nothing. If it was incomplete, only the clients that failed are planned again.

## What is not retried

Lambda repeats a failed function twice by default. We turned that off. Short problems are already retried inside the run, and the rest, such as a revoked sign-in, need a person.

## For a real client

Decide with them who gets the alert and what that person does next. Then break things on purpose before launch. The [four drills](../deploy.md#failure-drills) are a starting list.
