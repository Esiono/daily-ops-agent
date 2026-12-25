# 5. Mistakes made while building it

Each of these happened. The dates, tests and details are in [incidents.md](../incidents.md).

## The score was perfect and the plan was wrong

In the second eval, one plan told an assistant to turn on a client's paid ads and then tell the client. The client's notes said the owner approves ads first. The eval gave that plan a full score, because nobody had written a check for it. We found it by reading the plans. The client was invented and no ad ran.

We added the rule to the prompt and the situation to the eval.

**Lesson:** a score only covers what you thought of. Read the output too, and turn each surprise into a case.

## Zero problems found, because nothing ran

In the first eval, the smaller model scored zero. The API had refused every request: our tool definitions were too complex for that model's strict mode. The eval counted each refusal as a bad answer. Two safety targets even showed as "met", because there was no output to break them.

Now the eval stops on an API error and doesn't score the run. `doctor`, the command that checks the connections, sends the real request to each model and not just a "does this model exist".

**Lesson:** make "it didn't run" look different from "it ran badly". Without that, we would have rejected the model for the wrong reason.

## Everything was urgent

In the first live run, all seven tasks came out as high priority. Claude looked at one client at a time and had no definition of "high". Nobody could tell what to do first.

Code now sets the priority from the dates.

**Lesson:** if a rule fits in one sentence, write it in code. Use the model for what doesn't.

**Explain it back:** which of these three would better tests have caught, and which needed a person to look?
