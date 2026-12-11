# ---------------------------------------------------------------- DynamoDB (on-demand, cifrado por defecto)
resource "aws_dynamodb_table" "txn" {
  name             = "${local.p}-txn"
  billing_mode     = "PAY_PER_REQUEST"
  hash_key         = "PK"
  range_key        = "SK"
  stream_enabled   = true
  stream_view_type = "NEW_IMAGE" # Relay Outbox consume INSERT de ítems OUTBOX
  attribute {
    name = "PK"
    type = "S"
  }
  attribute {
    name = "SK"
    type = "S"
  }
  attribute {
    name = "GSI1PK"
    type = "S"
  }
  attribute {
    name = "GSI1SK"
    type = "S"
  }
  global_secondary_index {
    name            = "GSI1"
    hash_key        = "GSI1PK"
    range_key       = "GSI1SK"
    projection_type = "ALL"
  }
  ttl {
    attribute_name = "ttl"
    enabled        = true
  }
  server_side_encryption { enabled = true }
  tags = { initiative = "i01" }
}

resource "aws_dynamodb_table" "offer" {
  name         = "${local.p}-offer-view"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "term"
  range_key    = "sectionId"
  attribute {
    name = "term"
    type = "S"
  }
  attribute {
    name = "sectionId"
    type = "S"
  }
  server_side_encryption { enabled = true }
  tags = { initiative = "i01" }
}

resource "aws_dynamodb_table" "simple" {
  for_each     = { correlation = "i01", idempotency = "i01" }
  name         = "${local.p}-${each.key}"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  attribute {
    name = "PK"
    type = "S"
  }
  ttl {
    attribute_name = "expiresAt"
    enabled        = true
  }
  server_side_encryption { enabled = true }
  tags = { initiative = each.value }
}

resource "aws_dynamodb_table" "composite" {
  for_each     = { timeline = "shared", mock-state = "shared" }
  name         = "${local.p}-${each.key}"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"
  attribute {
    name = "PK"
    type = "S"
  }
  attribute {
    name = "SK"
    type = "S"
  }
  ttl {
    attribute_name = "expiresAt"
    enabled        = true
  }
  server_side_encryption { enabled = true }
  tags = { initiative = each.value }
}

locals {
  tables = {
    TABLE_TXN         = aws_dynamodb_table.txn.name
    TABLE_OFFER       = aws_dynamodb_table.offer.name
    TABLE_CORRELATION = aws_dynamodb_table.simple["correlation"].name
    TABLE_IDEMPOTENCY = aws_dynamodb_table.simple["idempotency"].name
    TABLE_TIMELINE    = aws_dynamodb_table.composite["timeline"].name
    TABLE_MOCK        = aws_dynamodb_table.composite["mock-state"].name
  }
  arn = {
    txn         = aws_dynamodb_table.txn.arn
    offer       = aws_dynamodb_table.offer.arn
    correlation = aws_dynamodb_table.simple["correlation"].arn
    idempotency = aws_dynamodb_table.simple["idempotency"].arn
    timeline    = aws_dynamodb_table.composite["timeline"].arn
    mock        = aws_dynamodb_table.composite["mock-state"].arn
  }
}

# ---------------------------------------------------------------- SQS + DLQ (PAT06/PAT16)
resource "aws_sns_topic" "alarms" {
  count = var.alarm_email == "" ? 0 : 1
  name  = "${local.p}-alarms"
}

resource "aws_sns_topic_subscription" "alarms" {
  count     = var.alarm_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alarms[0].arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

locals {
  queues = {
    registration = { vis = 30, initiative = "i01" } # timeout Lambda 15 s < visibilidad 30 s; 5 recepciones
    result       = { vis = 60, initiative = "i01" }
    confirmation = { vis = 60, initiative = "i01" }
    callback     = { vis = 60, initiative = "i01" }
    cqrs         = { vis = 60, initiative = "i01" }
    trace        = { vis = 60, initiative = "shared" }
    lms          = { vis = 60, initiative = "i01" }
    gcp          = { vis = 60, initiative = "i02" }
  }
}

module "queue" {
  source                     = "../../modules/aws-queue"
  for_each                   = local.queues
  name                       = "${local.p}-${each.key}"
  visibility_timeout_seconds = each.value.vis
  max_receive_count          = 5
  initiative                 = each.value.initiative
  alarm_actions              = var.alarm_email == "" ? [] : [aws_sns_topic.alarms[0].arn]
}

# DLQ para registros envenenados del stream (Relay Outbox)
resource "aws_sqs_queue" "relay_dlq" {
  name                      = "${local.p}-relay-stream-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
  tags                      = { initiative = "i01" }
}
