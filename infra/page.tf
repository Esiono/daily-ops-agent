# The public page's data: one small file that anyone can read and only the run function can write.
# The page itself is in site/, on GitHub Pages. Run records stay in DynamoDB, which is private.
resource "aws_s3_bucket" "page" {
  bucket = "daily-ops-agent-live"
}

# AWS blocks public buckets by default. This one may have a public policy, but no public ACLs.
resource "aws_s3_bucket_public_access_block" "page" {
  bucket                  = aws_s3_bucket.page.id
  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = false
  restrict_public_buckets = false
}

resource "aws_s3_bucket_policy" "page" {
  bucket = aws_s3_bucket.page.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AnyoneCanReadTheLiveFile"
      Effect    = "Allow"
      Principal = "*"
      Action    = "s3:GetObject"
      Resource  = "${aws_s3_bucket.page.arn}/live.json"
    }]
  })
  depends_on = [aws_s3_bucket_public_access_block.page]
}

# Lets the page on GitHub Pages load the file from another domain.
resource "aws_s3_bucket_cors_configuration" "page" {
  bucket = aws_s3_bucket.page.id
  cors_rule {
    allowed_methods = ["GET"]
    allowed_origins = ["https://esiono.github.io"]
  }
}
