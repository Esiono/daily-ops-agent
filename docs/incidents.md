# Incidents

Real failures, newest first.

## 2027-01-01: one of five clients got no plan

**Symptom.** The 7:00 run ended as "partial". Four clients got their plans. One got "Claude did not hand in a valid plan", so a person had to review it. The live page shows both rejected plans. The client had one open task, due the next day, so nothing was late.

**Cause.** The wrong year of December 31 had sent that work out two days early, as a task that only our memory knew. On January 1 the tracker had it too, as T-504, due January 2. Claude's first plan said it was due today. The validator answered only that this was not true. Claude removed the task, and with it the only mention of the saved note. The validator wants every note continued or closed, so it rejected the second plan as well, and a plan gets only one repair. The rejected plans aren't saved, so the link between task and note is our reading of the two messages.

**Fix.** That rejection now says what to do with the note: close it and cite the tracker task, because the tracker has the work now. The fix for the wrong year removes the first step of the chain.

**Tests.** `test_a_note_that_reached_the_tracker_early_is_sent_back_with_the_way_out`. The same evening we deployed the fix and retried that client on AWS with the real Haiku. It made the same first mistake, the new message told it to close the note, and the second plan passed.

## 2026-12-31: a task due on January 2, 2027 was saved as due in 2026

**Symptom.** On the last day of the year, an invented client asked by email for ads to be live by January 2. The agent gave the work out with the due date 2026-01-02. The date made it look very late, so it came out with high priority. We found it the same evening, by reading the plan. The title had the right day, and the work went out two days early.

**Cause.** The email names the day without a year, and the agent wrote the current one. Our validator then made it worse. The trace shows that the first plan had a commitment that the validator called "due already, so make it a task". That plan isn't saved, but the wrong year is the likely reason. No sample day had crossed New Year before.

**Fix.** A due date from before its source was written is now rejected, with a message to check the year. The prompt says that a day without a year means the next one after the source was written.

**Tests.** `test_a_due_date_with_the_wrong_year_is_sent_back`. We also repeated that client's morning once with the real Haiku. It wrote 2026 again, the check sent the plan back, and the second try had 2027. So the check in code fixes it, and the prompt alone doesn't. The eval on the same code found 35 of 36 issues with no false tasks. The miss was [a false alarm of the scorer](../evals/results/README.md), which is fixed for the next eval.

## 2026-12-27: a client's request was left out of the plan, and the run said "succeeded"

**Symptom.** On the third scheduled morning, an invented client asked by email for a closed-for-training notice and a website banner, due two days later. The plan had no task, question or commitment for it. We found it a day later, by reading the saved plans by hand. The sample tracker got the task the next day, so nothing was lost here. For a real client it could have been.

**Cause.** The prompt had no place for it. New work due by tomorrow is a task, and work "promised" for a later day is a commitment, but this was asked for, not promised. The validator demanded late tasks and finished work, because code can see those in the tracker. It never asked what happened to a new email.

**Fix.** Commitments now include work that was asked for. Every new email or transcript must be used in the plan, or listed in `no_action` with a reason. Otherwise the plan is rejected and Claude corrects it. Code can't judge whether the reason is right, but the summary email shows it to a person. After missed mornings, "new" goes back to the client's last plan. A request due later is the 14th eval case. In an eval with the real Haiku, 3 of 3 runs kept that request as a commitment. The old code was never scored on this case, and in those runs the new check didn't have to reject any plan.

**Tests.** `test_a_new_email_cannot_be_skipped_in_silence`, and case 14 in `test_each_case_fails_when_its_part_is_wrong`.

## 2026-12-24: Haiku planned to turn on paid ads without the client's approval

**Symptom.** In one plan of the second eval, the steps told an assistant to turn the Google Ads campaign on and then email the client that it was live. The client's notes say the owner approves ads by email. The eval still gave that plan a full score. We found it by reading the plans by hand. It was an eval with invented clients, so no ad ran.

**Cause.** The prompt gave the notes to Claude but never said that an approval in them comes before the work goes live. No eval case checked it, so the score couldn't show it.

**Fix.** The prompt now says that a step gets the approval before the step that publishes, turns on or pays for something. Client approval is the 13th eval case. In the third eval, every Haiku plan waited for the approval. The case reads the wording of the steps, so they are still read by hand after each eval. The validator doesn't enforce the rule, because the approval is free text in the notes.

**Tests.** `test_approval_has_to_come_before_the_launch`, and case 13 in `test_each_case_fails_when_its_part_is_wrong`.

## 2026-12-23: Haiku refused every request in the first eval

**Symptom.** [The report for Haiku](../evals/results/2026-12-23-claude-haiku-5-5.md) showed no issues found and no plan for any client. Two targets counted as met, but only because there was no output to break them.

**Cause.** Every request got a 400 error: "The compiled grammar is too large, which would cause performance issues. Simplify your tool schemas or reduce the number of strict tools." In strict mode, Claude's API compiles the tool schemas, and [the size it accepts has internal limits](https://platform.claude.com/docs/en/build-with-claude/structured-outputs/schema-rules#schema-complexity-limits). Sonnet accepted the same tools. The large schema of `submit_plan` is the likely cause, but we didn't test each tool alone.

Two gaps let it get that far. `doctor` only checked that each model exists. The eval treated a refused request like a bad answer and gave it a score.

**Fix.** The tools no longer use strict mode, and our code checks every input. `doctor` sends the real prompt and tools to each model. The eval stops at an API error and doesn't score that run. The same night, `doctor` confirmed that both real models accept the request. Whether Haiku writes valid plans is for the second eval to show.

**Tests.** `test_doctor_sends_the_real_request_and_names_the_model_that_refuses_it`, `test_a_refused_request_is_not_scored_as_a_bad_answer`, `test_wrong_tool_names_and_arguments_are_answered_not_raised`.

## 2026-12-23: every task was high priority in the first live run

**Symptom.** All 7 tasks in the first live run of every client came out as high priority. An assistant couldn't tell what to do first.

**Cause.** Claude chose the priority, one client at a time, and never saw the other clients' tasks. Nothing in the prompt or the code said what high means.

**Fix.** Code now sets the priority from the dates: late is high, due today, stuck or undated is medium, and due later is low. Claude no longer writes a priority.

**Tests.** `test_priority_follows_the_dates`, and the order check in `test_what_is_delivered`.
