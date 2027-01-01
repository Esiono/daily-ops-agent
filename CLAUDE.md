# Daily Ops Agent

Read `SPEC.md` before starting a milestone. It holds the design decisions. If the code needs to differ from it, propose the change and update SPEC.md in the same PR.

# Checks

Run before calling anything done:

    uv run ruff check . && uv run ruff format --check . && uv run pytest -q

For infrastructure: `terraform fmt -check -recursive` and `terraform validate`.
Tests use fakes for Google, Telegram and Claude, so they run offline and cost nothing.

# How we work

- Speed first: build the thinnest version that meets the milestone's "Done when", then move on. Put nice-to-haves in `docs/later.md`.
- One branch and one PR per milestone, with small commits. Push often.
- Reuse patterns from the `Esiono/invoiceflow` repository (Claude client wrapper, pricing, Terraform layout, CI) when they fit. Copy and simplify; don't import from it, and don't change it.
- Prefer code Eduardo can explain line by line: small functions, plain names, no clever abstractions. Add a dependency only when it clearly saves work, and say why.
- Each milestone adds `docs/build-log/Mx.md`: what was built, main decisions and rejected alternatives, what broke, and the proof that it works.
- When something real breaks, add it to `docs/incidents.md` that day: symptom, cause, fix, test.
- Every number in the docs comes from a saved file in `evals/results/` or a run record.

# Ask first

- merging a PR or releasing a version
- the first `terraform apply`, any apply that deletes or replaces resources, and any `terraform destroy`
- anything that adds a monthly cost, with the expected amount
- an eval run expected to cost more than 3 USD
- sending to any recipient other than the configured test account and Telegram chat

`.claude/settings.json` has matching `ask` rules for the Terraform commands. Cloud threads have no AWS credentials.

# What Claude Code can't do here

`.claude/settings.json` also blocks `.env` files, `~/.config/daily-ops-agent`, `~/.aws` and Terraform state, with deny rules, a hook and the sandbox. Every command that needs them is run by Eduardo in his own terminal: evals with `--go`, `daily-ops` commands that use real accounts, `aws` and Terraform `plan`, `apply` and `destroy`. Give him the exact command, and don't work around the block. Force pushes are blocked too.

While a sandboxed command runs, `git status` can list placeholder files such as `.bashrc`. Name the files in `git add`, never `git add .`.

# Secrets and privacy

- Local secrets live outside the repo in `~/.config/daily-ops-agent/`. Deployed secrets live in SSM under `/daily-ops-agent/`. Tell Eduardo which file or parameter to fill in; don't ask him to paste a value in chat.
- Secret scanning runs in a pre-commit hook and in CI.
- The repo is public. Keep out job posts, client names, proposals, rates, interview notes and learning packs. This includes commit messages and PR text.
- The live page publishes only fields on its allow list. Adding a field needs a matching test.
- Sample data uses invented people and `.example` domains. The README states that the data is simulated.
