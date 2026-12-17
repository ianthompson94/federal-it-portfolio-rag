variable "project_id" {
  description = "Globally unique id for the new project."
  type        = string
}

variable "org_id" {
  description = "Organization number that owns the project."
  type        = string
}

variable "billing_account" {
  description = "Billing account id. Keep it out of the repo."
  type        = string
  sensitive   = true
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "monthly_budget_usd" {
  description = "Actual spend at which billing is disabled."
  type        = number
  default     = 25

  validation {
    condition     = var.monthly_budget_usd >= 1 && floor(var.monthly_budget_usd) == var.monthly_budget_usd
    error_message = "Use a whole number of dollars, 1 or more."
  }
}

variable "daily_query_limit_gib" {
  description = "GiB BigQuery may scan per day, for the whole project."
  type        = number
  default     = 50

  validation {
    condition     = var.daily_query_limit_gib >= 1
    error_message = "Must be at least 1 GiB."
  }
}
