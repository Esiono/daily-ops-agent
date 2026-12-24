# Eval results

Results of real eval runs only, exactly as the eval saved them. Scripted answers are never saved here.

| Eval | Commit tested | Valid | Notes |
|---|---|---|---|
| [2026-12-23, Sonnet 5.6](2026-12-23-claude-sonnet-5-6.md) | `766313b` | yes | 30 of 30 planted issues found, 2 false tasks |
| [2026-12-23, Haiku 5.5](2026-12-23-claude-haiku-5-5.md) | `766313b` | **no** | The API refused every request, so its zeros say nothing about the model. See the [incident](../../docs/incidents.md) |

The answer key was corrected once, before the first eval. The reason is in the [M3 build log](../../docs/build-log/M3.md).
