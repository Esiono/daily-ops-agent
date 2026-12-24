# EventBridge Scheduler knows time zones, so 7:00 stays 7:00 when the clocks change.
resource "aws_scheduler_schedule" "function" {
  for_each                     = local.functions
  name                         = "daily-ops-${each.key}"
  schedule_expression          = each.value.schedule
  schedule_expression_timezone = "America/Tijuana"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.function[each.key].arn
    role_arn = aws_iam_role.scheduler.arn

    # If Lambda can't be started, try again for up to 15 minutes. Later than that, the 7:30 check
    # has already told a person.
    retry_policy {
      maximum_event_age_in_seconds = 900
      maximum_retry_attempts       = 5
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name = "daily-ops-scheduler"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "scheduler.amazonaws.com" }
      Condition = {
        StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
      }
    }]
  })
}

resource "aws_iam_role_policy" "scheduler" {
  name = "start-functions"
  role = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "lambda:InvokeFunction"
      Resource = [for function in aws_lambda_function.function : function.arn]
    }]
  })
}
