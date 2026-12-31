# One zip with all the code, three functions that start at different places in it.
# scripts/build_lambda.sh makes the folder.
data "archive_file" "code" {
  type        = "zip"
  source_dir  = "${path.module}/../build/lambda"
  output_path = "${path.module}/../build/lambda.zip"
}

resource "aws_cloudwatch_log_group" "function" {
  for_each          = local.functions
  name              = "/aws/lambda/daily-ops-${each.key}"
  retention_in_days = 30
}

resource "aws_iam_role" "function" {
  for_each = local.functions
  name     = "daily-ops-${each.key}"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "function" {
  for_each = local.functions
  name     = "permissions"
  role     = aws_iam_role.function[each.key].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(each.value.permissions, [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = ["${aws_cloudwatch_log_group.function[each.key].arn}:*"]
    }])
  })
}

resource "aws_lambda_function" "function" {
  for_each         = local.functions
  function_name    = "daily-ops-${each.key}"
  role             = aws_iam_role.function[each.key].arn
  runtime          = "python3.12"
  handler          = each.value.handler
  timeout          = each.value.timeout
  memory_size      = each.value.memory
  filename         = data.archive_file.code.output_path
  source_code_hash = data.archive_file.code.output_base64sha256

  environment {
    variables = {
      DAILY_OPS_STORE       = "aws"
      DAILY_OPS_PAGE_BUCKET = aws_s3_bucket.page.bucket
    }
  }

  depends_on = [aws_cloudwatch_log_group.function, aws_iam_role_policy.function]
}

# Without this Lambda would repeat a failed run twice. A failure here needs a person (a revoked
# sign-in, a rejected key), and short problems are already retried inside the run.
resource "aws_lambda_function_event_invoke_config" "function" {
  for_each               = local.functions
  function_name          = aws_lambda_function.function[each.key].function_name
  maximum_retry_attempts = 0
}
