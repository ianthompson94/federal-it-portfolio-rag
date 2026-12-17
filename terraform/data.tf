resource "google_storage_bucket" "raw" {
  project                     = google_project.this.project_id
  name                        = "${var.project_id}-raw"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  versioning {
    enabled = true
  }

  lifecycle {
    prevent_destroy = true
  }

  depends_on = [google_project_service.required]
}

resource "google_bigquery_dataset" "this" {
  for_each = {
    raw     = "Every row of every snapshot as text, with lineage"
    history = "One row per version of each record, rebuilt from raw"
    ops     = "Data freshness"
  }

  project     = google_project.this.project_id
  dataset_id  = each.key
  description = each.value
  location    = var.region
  depends_on  = [google_project_service.required]
}
