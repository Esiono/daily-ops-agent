# Incidents

Real failures, newest first.

## 2026-12-23: Haiku refused every request in the first eval

**Symptom.** [The report for Haiku](../evals/results/2026-12-23-claude-haiku-5-5.md) showed no issues found and no plan for any client. Two targets counted as met, but only because there was no output to break them.

**Cause.** Every request got a 400 error: "The compiled grammar is too large, which would cause performance issues. Simplify your tool schemas or reduce the number of strict tools." In strict mode, Claude's API compiles the tool schemas, and [the size it accepts has internal limits](https://platform.claude.com/docs/en/build-with-claude/structured-outputs/schema-rules#schema-complexity-limits). Sonnet accepted the same tools. The large schema of `submit_plan` is the likely cause, but we didn't test each tool alone.

Two gaps let it get that far. `doctor` only checked that each model exists. The eval treated a refused request like a bad answer and gave it a score.

**Fix.** The tools no longer use strict mode, and our code checks every input. `doctor` sends the real prompt and tools to each model. The eval stops at an API error and doesn't score that run. The same night, `doctor` confirmed that both real models accept the request. Whether Haiku writes valid plans is for the second eval to show.

**Tests.** `test_doctor_sends_the_real_request_and_names_the_model_that_refuses_it`, `test_a_refused_request_is_not_scored_as_a_bad_answer`, `test_wrong_tool_names_and_arguments_are_answered_not_raised`.
