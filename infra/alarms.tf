# The second way to hear about a problem, for when Telegram is the part that is down.
variable "alert_email" {
  description = "Gets an email when a function ends with an error. AWS asks this address to confirm."
  type        = string
}

resource "aws_sns_topic" "alarms" {
  name = "daily-ops-alarms"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_cloudwatch_metric_alarm" "errors" {
  for_each            = local.functions
  alarm_name          = "daily-ops-${each.key}-errors"
  alarm_description   = "The daily-ops-${each.key} function ended with an error. Its log is in /aws/lambda/daily-ops-${each.key}."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.function[each.key].function_name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching" # no data only means the function didn't run
  alarm_actions       = [aws_sns_topic.alarms.arn]
}
