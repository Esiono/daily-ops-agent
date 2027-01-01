# Eval results

Results of real eval runs only, exactly as the eval saved them. Scripted answers are never saved here.

| Eval | Commit tested | Valid | Notes |
|---|---|---|---|
| [2026-12-23, Sonnet 5.6](2026-12-23-claude-sonnet-5-6.md) | `766313b` | yes | 30 of 30 planted issues found, 2 false tasks |
| [2026-12-23, Haiku 5.5](2026-12-23-claude-haiku-5-5.md) | `766313b` | **no** | The API refused every request, so its zeros say nothing about the model. See the [incident](../../docs/incidents.md) |
| [2026-12-24, Sonnet 5.6](2026-12-24-claude-sonnet-5-6.md) | `55676a5` | yes | 30 of 30 |
| [2026-12-24, Haiku 5.5](2026-12-24-claude-haiku-5-5.md) | `55676a5` | yes | 30 of 30, but one plan turned ads on without the client's approval, which no case checked. See the [incident](../../docs/incidents.md) |
| [2026-12-24, Sonnet 5.6, 17:59](2026-12-24-claude-sonnet-5-6-175943.md) | `3679411` | yes | 33 of 33 |
| [2026-12-24, Haiku 5.5, 17:57](2026-12-24-claude-haiku-5-5-175717.md) | `3679411` | yes | 32 of 33. The miss, case 13 in run 2, is a false alarm of the scorer: the plan did wait for the approval. The score stays as saved |
| [2026-12-30, Haiku 5.5](2026-12-30-claude-haiku-5-5.md) | `91acbab` | yes | 36 of 36, with a new case 14: a request due later must be remembered. One run noted a client instruction only in `no_action`, which no message showed |
| [2026-12-30, Haiku 5.5, 17:30](2026-12-30-claude-haiku-5-5-173038.md) | `f161005` | yes | 36 of 36. Same cases, after `no_action` was added to the summary email |
| [2026-12-31, Haiku 5.5](2026-12-31-claude-haiku-5-5.md) | `e7ec412` | yes | 35 of 36. The miss, case 13 in run 3, is a false alarm of the scorer: it read "start one if none exists" as turning the ads on, but the plan did wait for the approval. The score stays as saved |

The number of cases grew from 12 to 13 and then 14, so the totals are not directly comparable.

The answer key was corrected once, before the first eval. The reason is in the [M3 build log](../../docs/build-log/M3.md).
