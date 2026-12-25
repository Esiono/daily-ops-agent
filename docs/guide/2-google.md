# 2. Connecting Gmail, Drive and Sheets

## Two sign-ins, on purpose

| Who | Can do | Can't do |
|---|---|---|
| The agent | Read Gmail and Drive, edit Sheets, email its own address | Email anyone else, change Drive files |
| The seeder, which writes the sample data | Add sample emails, create its own files | Run in the agent's code |

The agent asks Google for `gmail.send.self`. With it, Google itself refuses any recipient other than the account's own address. That holds even if our code has a bug.

Google has no permission for "only these two tabs". That limit is in our code, in the one function every call goes through ([`google_mcp.py`](../../src/daily_ops/google_mcp.py)):

```python
if not all(cells.startswith(WRITABLE_TABS) for cells in ranges):
    raise ValueError(f"The agent may only write to Today and Log, not {ranges}")
```

## Why Google's MCP servers

MCP is a standard way to offer tools to AI models. Google runs MCP servers for Gmail, Drive and Sheets, and its [terms for AI tools](https://workspace.google.com/terms/ai-tools/) ask AI-driven tools to use them. The seeder has no model in it, so it uses the normal Google APIs.

Claude never sees Google's tools. It sees six small ones of ours, such as `read_email_thread`, and none of them has a client parameter. The code already knows which client it is working on, so Claude can't ask for another one.

## Matching an email to a client

A thread is used only if the client is the only outside company in it. Otherwise a message with two clients in copy could carry one client's news into the other's plan. A linked file is opened only if it sits in that client's folder, because a person typed the link.

## When Google fails

- Reads are tried again after 2, 4 and 8 seconds.
- Writes are tried once. A send that timed out may have arrived, so trying again could send it twice.
- "The file doesn't exist" and "Google is down" are different errors. The first becomes a flag for a person. The second must not, or a bad minute at Google would accuse someone of not doing their work.

## For a real client

Create the app inside their Google Workspace, as an internal app that their admin approves. This project's Personal mode only works for the account that created it.

**Explain it back:** which limits here would still hold if our code had a bug, and which wouldn't?
