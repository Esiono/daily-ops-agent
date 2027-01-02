# Deploy and operate

Run everything from the repository folder, in your own terminal, on the computer that has `~/.config/daily-ops-agent/`. Claude Code can't run these commands, because [its settings](../.claude/settings.json) block the secrets, the AWS sign-in and Terraform's state. It needs the AWS CLI signed in with a default region, Terraform 1.10 or newer, and `uv`. A login lasts 12 hours at most, so start with:

    aws login --profile daily-ops
    export AWS_PROFILE=daily-ops
    unset AWS_REGION AWS_DEFAULT_REGION
    aws sts get-caller-identity

Check that the last command prints the account number you expect. The `unset` line matters if your terminal sets a region: the AWS CLI obeys `AWS_REGION` but the Python library doesn't, so the secrets and the functions could end up in different regions.

## Expected cost

| What | Per month | How it was estimated |
|---|---|---|
| Claude with Haiku, the default | under 1 USD | 31 runs at 0.027 USD, the high estimate from `evals/estimate.py`. The limit of 0.15 USD a run keeps the worst month near 5 USD |
| Claude with Sonnet | about 4.20 USD | 31 runs at 0.1358 USD, the cost of the first full live run on 2026-12-23. The limit of 0.35 USD a run keeps the worst month near 11 USD |
| Public page | about 0 | One file of a few KB in S3, written once a day. Reading it 100,000 times costs about 0.04 USD in requests, and the first 100 GB of traffic a month are free for the account. GitHub Pages is free for a public repository |
| AWS | under 0.50 USD | Three alarms at 0.10 USD and a few cents of Lambda and DynamoDB, if no free tier applies. With the free tier it is close to 0 |

## First deploy

1. Check that this account has EventBridge Scheduler. An empty list is a good answer; `AccessDenied` is not (see the end of this page).

       aws scheduler list-schedules

2. Copy the private files to SSM.

       uv run daily-ops push

3. Create `infra/terraform.tfvars` with the address for error emails. Git ignores this file.

       cp infra/terraform.tfvars.example infra/terraform.tfvars

4. Build, look at the plan, then apply. The first apply creates 30 resources.

       scripts/build_lambda.sh
       terraform -chdir=infra init
       terraform -chdir=infra plan -out=tfplan
       terraform -chdir=infra apply tfplan

5. Open the email from AWS Notifications and press "Confirm subscription". Until then, error emails don't arrive.

6. Start each function once, in this order, and read its log.

       aws lambda invoke --function-name daily-ops-advance --cli-read-timeout 900 /dev/stdout
       aws lambda invoke --function-name daily-ops-run --cli-read-timeout 900 /dev/stdout
       aws lambda invoke --function-name daily-ops-check /dev/stdout
       aws logs tail /aws/lambda/daily-ops-run --since 1h

A code change needs only step 4. A new Google sign-in or key needs only step 2.

## Public page

The page is in `site/`. A push to `main` that changes it, or the saved evals, publishes it to GitHub Pages.

1. Once, in the repository: Settings, Pages, "Build and deployment", Source: **GitHub Actions**.
2. The bucket's name, `daily-ops-agent-live`, is in `infra/page.tf`, `site/index.html` and `site/page.js`. Bucket names are unique across AWS, so another deploy needs its own name in all three, and its own page address in `infra/page.tf`.
3. The page shows its first run after the next morning run. Starting `daily-ops-run` by hand also updates it, and doesn't deliver again if today's run already succeeded.

To look at the page locally with a sample run:

    uv run python scripts/build_site.py --sample
    uv run python -m http.server 8000 --directory build/site

## After the deploy

The deployed agent keeps its own records. A plain `uv run daily-ops run` on a computer doesn't see them, so it would deliver a second time. To work on the deployed agent, put `DAILY_OPS_STORE=aws` in front:

    DAILY_OPS_STORE=aws uv run daily-ops run --resend email

## Failure drills

Each one must end in an alert. A run that already succeeded today does nothing, so for drills 2 and 3 first delete today's record. The run then delivers again.

    aws dynamodb delete-item --table-name daily-ops-agent --key '{"pk":{"S":"run"},"sk":{"S":"2027-01-13"}}'

| Drill | How | Expected alert | Undo |
|---|---|---|---|
| Google sign-in revoked | Remove the app at https://myaccount.google.com/connections, start the run | Telegram: "The run stopped", with the sign-in command. Email from the alarm | `daily-ops auth agent`, `auth seeder`, `push` |
| Unreadable transcript | Delete all text in the newest transcript, start the run | Telegram: the client and "the file is empty" | Restore the document from its version history |
| Claude API error | Disable the key in the Claude Console, start the run | Telegram: "Claude rejected the API key". Email from the alarm | Enable the key |
| Schedule off for a day | Disable `daily-ops-run` in EventBridge Scheduler | Telegram at 7:30: "Today's run left no record" | Enable it |

## If the account doesn't have EventBridge Scheduler

AWS's list for accounts made with "Sign up for AWS (new)" names EventBridge but not EventBridge Scheduler. If step 1 is refused, `infra/schedule.tf` has to change to EventBridge rules. Rules only know UTC, so each one would fire at both possible hours (14:00 and 15:00 UTC for the run) and the function would stop unless it is 7:00 in Tijuana. This is not built, because it may not be needed.
