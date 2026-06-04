variable "project" {
  type    = string
  default = "genai-ops-mvp"
}

variable "region_primary" {
  type    = string
  default = "us-east-1"
}

variable "region_secondary" {
  type    = string
  default = "us-west-2"
}

variable "image_tag" {
  type        = string
  default     = "latest"
  description = "Container image tag to deploy (set by CI)."
}

variable "gemini_api_key" {
  type      = string
  sensitive = true
}

variable "pinecone_api_key" {
  type      = string
  sensitive = true
}

variable "pinecone_index" {
  type    = string
  default = "genai-ops-mvp"
}

variable "app_api_key" {
  type      = string
  sensitive = true
}

variable "admin_api_key" {
  type      = string
  sensitive = true
}

variable "desired_count" {
  type = number
  # 1 task keeps in-memory router/cache/queue state coherent across calls,
  # which makes the classroom failover/cache demos behave deterministically.
  # Bump to 2+ for production HA (use Redis-backed state in that case).
  default = 1
}

variable "cpu" {
  type    = number
  default = 512
}

variable "memory" {
  type    = number
  default = 1024
}
