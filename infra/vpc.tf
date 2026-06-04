# Use the account's default VPC in the primary region instead of provisioning
# new ones. This keeps the classroom demo well under the 5-VPC soft limit and
# removes ~30 resources we don't need — the multi-region routing story is
# demoed in the application layer (app/scaling/router.py).
#
# If you later want fully isolated VPCs, delete this file and restore the
# previous full-VPC terraform — the rest of the stack doesn't care.

data "aws_vpc" "default" {
  provider = aws.primary
  default  = true
}

data "aws_subnets" "default" {
  provider = aws.primary
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

locals {
  vpc_id     = data.aws_vpc.default.id
  subnet_ids = data.aws_subnets.default.ids
}
