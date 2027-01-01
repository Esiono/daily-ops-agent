# Later

Ideas that are not needed for v1.0.0.

- Ask the API for an automatic fallback model when Claude refuses a request. Today a refusal goes to a person.
- Warn when Gmail says it left messages out of a search for security reasons.
- Check the wording of `done_when` for vague phrases in code.
- Add cases to the eval that start with memory from an earlier day. Today the memory rules are tested in code only.
- Alert when both schedules are off. The 7:30 check notices a run that didn't start, but nothing notices a check that didn't start. The missing morning message is the only sign.
- Keep Terraform's state in S3. It is a file on one computer, so losing that folder would make the deploy hard to update or remove.
- Give the 7:30 check its own parameter with only the Telegram values. Today it can also read the Claude key.
- Say on the public page which eval cases failed, not only the totals.
- Reject a flag that says no difference was found. On 2026-12-25 a run flagged finished work as "cannot verify" and wrote "None found" as the difference.
- Make the alert about an unreadable source easier to read: the transcript's title instead of its id, each file once, and "Finished, but one source couldn't be read" instead of "The run ended as succeeded".
- Add an eval day that crosses New Year. The eval's fixed day is January 13, so it can't show the wrong year of 2026-12-31.
- Ask the client before any step that spends money, also when the client's notes don't name who approves.
- Keep a client's new detail for an existing task as a commitment. In the evals of 2026-12-30, Haiku sometimes wrote such a detail only in `no_action`.
- Check the sender of each email. Google's `get_thread` returns no SPF, DKIM or DMARC result. `get_message` with `RAW` should include the header that has it, but only for simple emails without attachments. An email without a good result could then only lead to a question.
- Treat a phone number that isn't in the tracker or the client's notes as a sensitive change.
- Ask a separate small model whether a text gives orders to an AI, before the agent reads it.
