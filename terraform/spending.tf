# Spending protection (ADR 0002). The third layer, maximum_bytes_billed on every
# query, is in src/fitrag/bq.py.

# 1. Budget alert that triggers a function to disable billing.

resource "google_pubsub_topic" "budget" {
  project    = google_project.this.project_id
  name       = "budget-updates"
  depends_on = [google_project_service.required]
}

resource "google_billing_budget" "monthly" {
  provider        = google.in_project
  billing_account = var.billing_account
  display_name    = "${var.project_id} monthly"

  budget_filter {
    projects        = ["projects/${google_project.this.number}"]
    calendar_period = "MONTH"
  }

  amount {
    specified_amount {
      currency_code = "USD"
      units         = tostring(var.monthly_budget_usd)
    }
  }

  # These send emails. The cutoff itself compares actual spend to the budget.
  dynamic "threshold_rules" {
    for_each = [0.25, 0.5, 0.9, 1.0]
    content {
      threshold_percent = threshold_rules.value
    }
  }

  all_updates_rule {
    pubsub_topic   = google_pubsub_topic.budget.id
    schema_version = "1.0"
  }

  depends_on = [google_project_service.required]
}

resource "google_service_account" "cutoff" {
  project      = google_project.this.project_id
  account_id   = "billing-cutoff"
  display_name = "Disables billing when the budget is reached"
  depends_on   = [google_project_service.required]
}

# Can unlink billing from this project, and nothing else.
resource "google_project_iam_custom_role" "cutoff" {
  project = google_project.this.project_id
  role_id = "billingCutoff"
  title   = "Billing cutoff"
  permissions = [
    "resourcemanager.projects.deleteBillingAssignment",
    "resourcemanager.projects.get",
  ]
  depends_on = [google_project_service.required]
}

resource "google_project_iam_member" "cutoff" {
  project = google_project.this.project_id
  role    = google_project_iam_custom_role.cutoff.id
  member  = google_service_account.cutoff.member
}

resource "google_service_account" "trigger" {
  project      = google_project.this.project_id
  account_id   = "billing-cutoff-trigger"
  display_name = "Delivers budget messages to the cutoff function"
  depends_on   = [google_project_service.required]
}

resource "google_project_iam_member" "trigger_receiver" {
  project = google_project.this.project_id
  role    = "roles/eventarc.eventReceiver"
  member  = google_service_account.trigger.member
}

resource "google_service_account" "build" {
  project      = google_project.this.project_id
  account_id   = "function-build"
  display_name = "Builds the cutoff function"
  depends_on   = [google_project_service.required]
}

resource "google_project_iam_member" "build" {
  project = google_project.this.project_id
  role    = "roles/cloudbuild.builds.builder"
  member  = google_service_account.build.member
}

resource "google_storage_bucket" "function_source" {
  project                     = google_project.this.project_id
  name                        = "${var.project_id}-function-source"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  depends_on                  = [google_project_service.required]
}

data "archive_file" "cutoff" {
  type        = "zip"
  output_path = "${path.module}/.terraform/billing_cutoff.zip"

  dynamic "source" {
    for_each = ["main.py", "requirements.txt"]
    content {
      filename = source.value
      content  = file("${path.module}/functions/billing_cutoff/${source.value}")
    }
  }
}

resource "google_storage_bucket_object" "cutoff" {
  name   = "billing_cutoff-${data.archive_file.cutoff.output_sha256}.zip"
  bucket = google_storage_bucket.function_source.name
  source = data.archive_file.cutoff.output_path
}

resource "google_cloudfunctions2_function" "cutoff" {
  project  = google_project.this.project_id
  name     = "billing-cutoff"
  location = var.region

  build_config {
    runtime         = "python313"
    entry_point     = "billing_cutoff"
    service_account = google_service_account.build.id

    source {
      storage_source {
        bucket = google_storage_bucket.function_source.name
        object = google_storage_bucket_object.cutoff.name
      }
    }
  }

  service_config {
    available_memory      = "256M"
    timeout_seconds       = 60
    min_instance_count    = 0
    max_instance_count    = 1
    ingress_settings      = "ALLOW_INTERNAL_ONLY"
    service_account_email = google_service_account.cutoff.email

    environment_variables = {
      TARGET_PROJECT_ID = google_project.this.project_id
    }
  }

  event_trigger {
    trigger_region        = var.region
    event_type            = "google.cloud.pubsub.topic.v1.messagePublished"
    pubsub_topic          = google_pubsub_topic.budget.id
    retry_policy          = "RETRY_POLICY_RETRY"
    service_account_email = google_service_account.trigger.email
  }

  depends_on = [
    google_project_iam_member.build,
    google_project_iam_member.cutoff,
    google_project_iam_member.trigger_receiver,
  ]
}

resource "google_cloud_run_v2_service_iam_member" "trigger_invoker" {
  project  = google_project.this.project_id
  location = var.region
  name     = google_cloudfunctions2_function.cutoff.name
  role     = "roles/run.invoker"
  member   = google_service_account.trigger.member
}

# 2. Daily query quota for the whole project. BigQuery counts it in MiB.

resource "google_service_usage_consumer_quota_override" "daily_query" {
  provider       = google-beta
  project        = google_project.this.project_id
  service        = "bigquery.googleapis.com"
  metric         = urlencode("bigquery.googleapis.com/quota/query/usage")
  limit          = urlencode("/d/project")
  override_value = tostring(var.daily_query_limit_gib * 1024)
  force          = true
  depends_on     = [google_project_service.required]
}
