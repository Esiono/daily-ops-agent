# Everything the agent uses on AWS. Secret values are not here: `daily-ops push` puts them in SSM,
# so they never reach Terraform's state file.

terraform {
  required_version = ">= 1.10"
  required_providers {
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.8"
    }
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }
}

# No region here: it uses the AWS profile's, like `daily-ops push`. An AWS_REGION variable in the
# terminal would override it for Terraform only, so docs/deploy.md unsets it.
provider "aws" {
  default_tags {
    tags = { project = "daily-ops-agent" }
  }
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  parameters = "arn:aws:ssm:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:parameter/daily-ops-agent"

  # Each function may touch only what it needs. The agent can't read the seeder's Google token,
  # and the seeder can't read the agent's token, records or memory.
  functions = {
    run = {
      handler  = "daily_ops.lambda_handlers.run_handler"
      schedule = "cron(0 7 * * ? *)"
      timeout  = 900 # the most Lambda allows
      memory   = 512
      permissions = [
        {
          Effect = "Allow"
          Action = "ssm:GetParameter"
          Resource = [
            "${local.parameters}/secrets.env",
            "${local.parameters}/google_token_agent.json",
            "${local.parameters}/world.json",
          ]
        },
        {
          Effect   = "Allow"
          Action   = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:DeleteItem"]
          Resource = [aws_dynamodb_table.agent.arn]
        },
        {
          Effect   = "Allow"
          Action   = "s3:PutObject"
          Resource = ["${aws_s3_bucket.page.arn}/live.json"]
        },
      ]
    }
    check = {
      handler  = "daily_ops.lambda_handlers.check_handler"
      schedule = "cron(30 7 * * ? *)"
      timeout  = 60
      memory   = 512 # 256 left little room: the first check used 199
      permissions = [
        {
          Effect   = "Allow"
          Action   = "ssm:GetParameter"
          Resource = ["${local.parameters}/secrets.env"]
        },
        {
          Effect   = "Allow"
          Action   = ["dynamodb:GetItem"]
          Resource = [aws_dynamodb_table.agent.arn]
        },
      ]
    }
    advance = {
      handler  = "seeder.lambda_handler.advance_handler"
      schedule = "cron(30 6 * * ? *)"
      timeout  = 300
      memory   = 512
      permissions = [
        {
          Effect = "Allow"
          Action = "ssm:GetParameter"
          Resource = [
            "${local.parameters}/google_token_seeder.json",
            "${local.parameters}/world.json",
          ]
        },
        {
          Effect   = "Allow"
          Action   = "ssm:PutParameter"
          Resource = ["${local.parameters}/world.json"]
        },
      ]
    }
  }
}

# Run records, client memory and the lock that allows one run at a time.
resource "aws_dynamodb_table" "agent" {
  name         = "daily-ops-agent"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"
  range_key    = "sk"

  attribute {
    name = "pk"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }
  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}
