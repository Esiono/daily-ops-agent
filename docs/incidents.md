# Incidents

Real failures, newest first.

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
