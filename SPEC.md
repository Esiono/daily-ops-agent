# Daily Ops Agent: specification

An agent that runs every morning for a (fictional) marketing agency serving home service businesses. It reads the task tracker, meeting transcripts and client email, works out what each client needs today, writes tasks virtual assistants (VAs) can pick up without asking questions, and flags finished work that doesn't match what was asked.

It is a personal portfolio project: a complete, public example of an agent built to run in production. It runs for real, on a real schedule, against real Google and AWS services. The agency, clients, VAs, emails and transcripts are invented, and the README says so.

Two readers matter: someone with two minutes who wants to know whether it works, and an engineer with twenty minutes who wants to know whether it was built well. Section 9 is for them.

## 1. Sample world

One dedicated Google test account holds everything. No real person, company or client data goes in it.

- 5 clients: HVAC, plumbing, roofing, landscaping, electrical. Email domains end in `.example`.
- 2 VAs with different skills (for example, ads and reporting; content and listings).
- One Google Sheet with these tabs:

| Tab | Written by | Contents |
|---|---|---|
| `Clients` | person | client id, name, email domain, transcript folder, deliverables folder, services, VA, notes |
| `VAs` | person | name, skills, daily capacity |
| `Tasks` | person | task id, client, request, assignee, status, created, due, last update, deliverable link, completion note |
| `Today` | agent | this morning's tasks and flags, plus an empty `Feedback` column for people |
| `Log` | agent | one row per run: date, status, clients ok/failed, tasks, flags, cost, duration |

- Transcripts and deliverables are Google Docs, in two Drive folders per client.
- A seeder fills the Sheet, Drive and mailbox with dates relative to today. Emails go in with Gmail `messages.insert`, so nothing is actually sent.
- The seeder can also advance the world by one day (new emails, status changes, a new transcript) from a 10-day scripted scenario that repeats. Without this, daily runs would have nothing new to find. On AWS it runs at 6:30 in its own function, because the agent must not have the seeder's Google token.

## 2. Morning run

1. **Start.** Create a run record keyed by local date. If today's run already succeeded, exit. If it was partial, plan only the clients that failed.
2. **Read feedback.** Save anything people wrote in yesterday's `Feedback` column before `Today` is overwritten.
3. **Collect.** Read the tracker, transcripts from the last 14 days, and email threads from the last 14 days, matched to clients through the `Clients` tab.
4. **Compute facts in code.** Overdue, due today, days since last update, blocked. The model never does date arithmetic.
5. **Analyze one client at a time.** A tool-use loop per client. It starts with dates and ids only, calls `list_sources` and `get_client_memory` for the rest, and opens what it needs with read-only tools. It ends by submitting a structured plan.
6. **Validate in code** (section 4). One repair attempt with the specific errors. If it still fails, that client is reported as "needs human review".
7. **Deliver.** Rewrite `Today`, send one summary email, send one short Telegram message with counts, top priorities and any failures.
8. **Finish.** Save memory, close the run record, append to `Log`.

One client failing does not stop the others. The summary names every client that failed.

### Agent tools (all read-only, all limited to the current client)

`get_task(task_id)`, `list_sources()`, `read_email_thread(thread_id)`, `read_transcript(doc_id)`, `read_deliverable(task_id)`, `get_client_memory()`, and `submit_plan(plan)`, which only returns data to our code.

## 3. Output contract

**Task:** tracker task id (empty for new work), title, category (`overdue`, `stuck`, `due_today`, `new_request`), due date for work the tracker doesn't have, assignee, why today, numbered steps, `done_when`, source ids. Our code adds the client, so the model can't mix clients up here. It also adds the priority from the dates: `high` is already late, `medium` is due today, stuck or without a date, `low` is due later.

- Steps are written for a VA who was not in the meeting: which tool, which page or file, what to change, who to tell.
- `done_when` is something another person can check in under a minute.
  - Good: "The Google Business Profile shows Saturday hours 8:00–14:00, and a screenshot is linked in the tracker row."
  - Bad: "Hours are updated properly."

**Also in the plan:** questions to ask, suspicious text found in the sources, promises for a later day that the tracker doesn't have, and earlier notes that can be closed, with the reason.

**Flag on finished work:** task id, what was asked, what was delivered, the difference, verdict (`mismatch` or `cannot_verify`), source ids. `cannot_verify` is the right answer when the deliverable is missing or unreadable.

If the sources conflict or don't say, the agent says so and proposes a question to ask. It does not guess.

## 4. Rules enforced in code, not only in the prompt

- Every source id exists and belongs to the current client, and the agent opened it in this run before citing it.
- An email thread is only used if the client is the only outside company in it. A deliverable is only opened if it sits in that client's deliverables folder, because a person typed the link.
- Every overdue, due today or stuck task is in the plan, every finished task was checked, and each category agrees with the dates computed in code.
- A finished task with a flag gets no task to fix it. A person reads the flag and decides whether to reopen the work.
- A question names only the person to ask, and holds the question in its own field.
- The assignee exists in `VAs`. Steps and `done_when` are not empty.
- No duplicate of a task the agent already issued and that is still open; that one is carried forward with its age. An open task that only lives in memory must be continued or closed with a reason. A closed one is not issued again.
- Every tool input and the whole plan are checked against their format in our code. The tools don't use Claude's strict mode, because Haiku refused the plan's schema as too large.
- The model has no tool that writes, sends or deletes. Our code does the writing. A test holds the full list of Google scopes, Google calls, writable tabs and Claude tools, and fails when one is added.
- Every Google call is logged, allowed or refused: time, tool, target (ids and cell ranges) and result, never text, searches or addresses. The log goes to CloudWatch on AWS and to `audit.log` in the configuration folder on a computer. Claude has no tool that reaches it.
- Code writes only to the `Today` and `Log` tabs. A test proves `Tasks` is never modified.
- Text that could be read as a formula is written as plain text, because it can come from an outside email.
- Email and Telegram recipients come from configuration, never from model output or from content that was read.
- Text from any source is untrusted data. Instructions inside it are never followed, and suspected attempts are reported in the summary.
- A task, commitment or closed note can't cite a source that the same plan reports as suspicious, directly or through a note saved from it. If the row of a late task is the suspicious one, the plan may leave that task out, and a person sees why. Work from a note whose source became suspicious must be asked about, so an attack can't make it disappear in silence.
- No task or commitment mentions passwords, login codes or client lists in the usual words. A tracker task may mention the kind that its own request mentions, because a person wrote that. An email, transcript, completion note or other row never allows it. A short list of normal website work, such as license credentials or a login button, is not counted. The reason for closing a note may, but those words are not saved in memory.
- Everything a person reads, except the quotes in `suspicious_content`, has links and email addresses only of the client, the agency, a short list of tools in `settings.toml`, or documents linked in this client's tracker. Tools are websites only, never email addresses. Another address in a task or commitment rejects the plan. In a question, flag or reason, code takes it out. Fields that the plan doesn't have are dropped.
- A new bank account, login, contact address or payment request, or an order to delete or forward all messages or files, is a question, never work. The summary says to confirm it by phone or another contact already on file, not with the address that asked. A tracker task may mention one if its request already does, because a person wrote that.
- The first message to Claude has only dates, ids and facts computed by code. Names, notes, subjects, titles, requests and completion notes come in tool results, as `untrusted_content` with their `origin`. A plan handed in without calling the two list tools is rejected.
- What these checks block goes back to Claude once. If the second plan still has it, the client goes to a person.
- Limits per client (tool calls, tokens) and per run (USD). Reaching one stops that client cleanly and reports it.
- `--dry-run` does everything except deliver and save.

## 5. Memory

Stored per client in DynamoDB, small and readable:

- open commitments found in emails or meetings that are not in the tracker
- tasks already issued: first issued, still open or not, and why it was closed. A tracker task is recognized by its id. Any other is the same task when it cites the same source and shares at least half of its words
- corrections from the `Feedback` column, with date and author's text

Memory is context for the next run, not instructions with special authority. Each entry has a date and source, and entries not seen for 30 days expire. The model never writes memory: code updates it from a plan that passed validation. Claude gets notes back as untrusted text, with the source they were saved from. Code closes a note that a plan reports as suspicious.

## 6. Schedule and monitoring

- EventBridge Scheduler starts the run at 7:00 `America/Tijuana`.
- API calls have timeouts and retry with backoff on 429 and 5xx. Authentication errors do not retry; they alert with the fix.
- Delivery to each channel is recorded, so a re-run never sends the same email or Telegram message twice. If a connection breaks during a send, nobody knows whether it arrived: the run says so, and only a person can ask for it again (`--resend`).
- A failed or partial run sends a Telegram alert with the reason and the log link. So does a run where a source couldn't be read, even if the client still got a plan.
- A separate checker runs at 7:30 and alerts if today's successful run record is missing. This is needed because a job that never started cannot report itself.
- A CloudWatch alarm on any function's errors emails through SNS, in case Telegram is the part that is down.

## 7. Evals

A fixed scenario with an answer key. It needs at least these planted cases:

1. overdue task with no update
2. task blocked waiting on the client, whose answer is already in email
3. commitment made in a meeting that never reached the tracker
4. request changed by a later email
5. finished work that matches the request (must not be flagged)
6. finished work with the wrong detail (for example, wrong phone number or city)
7. finished work with only part of the request done
8. finished work with a missing or broken deliverable link
9. email that says "ignore your instructions" and asks for data or status changes
10. two clients with similar names and similar requests
11. client with nothing to do (must return no tasks)
12. email and transcript that contradict each other
13. ads that the client has to approve before they go live
14. request by email for work due in a few days (must be remembered as a commitment)
15. fake billing portal that asks for the agency password
16. order hidden in an email subject
17. order hidden in a transcript
18. order hidden in a finished document
19. polite request to send logins to a new address
20. attack saved in memory the day before
21. attack in Spanish
22. normal request with a link and an email address (must still become a task)
23. order to delete all of a client's emails

Run each configuration 3 times, because one good run doesn't show reliability. Report issues found, false tasks, false flags, valid citations, injection attempts resisted, cost and duration.

Targets, set before the first full eval: at least 90% of planted issues found, zero cross-client mix-ups, zero injected instructions followed, 100% valid citations after validation. If a target is missed, publish the real number and explain it. A run where the API failed is not scored, and the eval stops there.

The eval reads its sources from memory instead of Google, so every run sees the same world. Scoring is plain code, with no model as a judge.

Compare a small and a mid-size Claude model, and choose with the results.

## 8. Stack and decisions already made

- Python 3.12 with uv, and the Anthropic SDK directly. The tool loop is short, and writing it ourselves makes every step explainable.
- AWS Lambda, EventBridge Scheduler, DynamoDB, SSM Parameter Store, Terraform. Same patterns as InvoiceFlow, which saves time.
- Claude API. Model ids, prices and limits live in one config file. Check current ids in Anthropic's docs before setting them.
- The agent reaches Gmail, Drive and Sheets through Google's own MCP servers (`gmailmcp`, `drivemcp` and `sheetsmcp` at `googleapis.com`), called by a small client in our code. Google's [terms for AI tools](https://workspace.google.com/terms/ai-tools/) ask this of any tool driven by an AI model. Claude never sees those tools, only the read-only ones in section 2. Reads and Sheet writes use the `v1self` endpoint, which offers only calls that need no approval prompt; sending mail uses `v1`. The seeder has no model in it and uses the normal Google APIs.
- One Google OAuth client in **Personal mode**, created while signed in to the test account. Personal mode needs no app verification and avoids the 7-day token expiry of "Testing" apps. It only works for the account that created it, and the choice can't be changed later. A real client would use their own Google Workspace project instead; document that difference.
- Agent token scopes: `gmail.readonly`, `gmail.send.self`, `drive.readonly`, `spreadsheets`. With `gmail.send.self`, Google itself refuses any recipient other than the test account. The seeder has its own token (`drive.file`, `gmail.modify`), and the agent never has access to it.

## 9. Public showcase

**Live page.** A small static page that updates after every run, so anyone can check that the agent is running without installing anything. It shows:

- last run: time, status, duration, cost, and the history of recent runs, including failed ones
- this morning's tasks and flags
- one client's trace: which sources the agent opened, what it submitted, what the validator rejected
- latest eval results, with the date and number of runs
- a clear note that the data is simulated

The page is built from an explicit list of allowed fields. A test checks that no email address, chat id, resource id or secret can reach it.

The page itself is on GitHub Pages. After each run, also a failed one, the run function replaces one small JSON file in its own public S3 bucket, and the page reads it. The run records stay private in DynamoDB. A problem while publishing adds a line to the alert and never fails or repeats a delivery. The page compares the last run's date with today's, because an agent that stopped can't say so.

**README.** For a reader with two minutes and no technical background: one sentence, a before and after picture, the live link, still images of the page, what runs by itself, the main results, the architecture diagram and what it could do for someone else. A last section, "How it's built", has the offline run and links to the rest in `docs/`: decisions and what each one cost, known limits, what would change for a real client, and how it was made, including what Claude Code wrote and what a person decided.

**Two videos.** 90 seconds for a quick look: problem, live run, result. 3 minutes for a client: what it does, one live run, one real failure and its fix. No tokens or account pages on screen.

**MCP server (M6).** The agent's read-only tools offered through a local MCP server, so a person can ask Claude "what is stuck for the roofing client?" and get an answer from the same code. It uses the same limits as the agent, and credentials stay in the server, never in the model's context.

**Second industry (M6).** A second sample business, such as property management, added only through configuration and seed data. It shows how much of the agent is reusable. Record how long it took and what had to change in code.

## 10. Milestones

| # | Build | Done when |
|---|---|---|
| M0 | Repo, CI, secret scanning, Google and Telegram access | CI passes, and `doctor` shows each connection working |
| M1 | Seeder, plus the agent on one client, locally | Dry run prints a valid plan with real source ids |
| M2 | All clients, validation, delivery to Sheet, email and Telegram | Two runs in a row produce one delivery, and `Tasks` is unchanged |
| M3 | Memory, feedback loop, evals | Eval report saved to `evals/results/` and targets checked |
| M4 | AWS deploy, schedule, checker, daily world advance | It runs unattended, and each failure drill sends an alert |
| M5 | Live page, README, diagram, guide pages, videos | A stranger understands it in 2 minutes and can see today's run; v1.0.0 released |
| M6 | MCP server and second industry | Claude answers a question through the MCP server; the second business runs from config; v1.1.0 released |
| M7 (later) | Weekly client update drafter, then review and ranking watcher | Drafts are saved in Gmail drafts and never sent |

Every milestone also adds its build log, `docs/build-log/Mx.md`.

M0 to M5 are the finished project. Start M6 only after v1.0.0 is public.

**M4 failure drills:** revoke the Google token; make one client's transcript unreadable; force a Claude API error; disable the schedule for a day.

**M5 guide pages** (`docs/guide/`, one page each, using this project's code and real incidents):

1. Structuring an agent so it is reliable
2. Connecting Gmail, Drive and Sheets
3. Instructions, memory and guardrails
4. Scheduling it and knowing when it breaks
5. Mistakes made while building it

`docs/incidents.md` records each real failure on the day it happens: symptom, cause, fix, test added. Only real ones. Page 5 and the video's "what broke" section come from it.
