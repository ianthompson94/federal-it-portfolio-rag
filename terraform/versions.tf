terraform {
  required_version = ">= 1.8.0"

  # State holds the billing account id, so its path is given at init (docs/RUNBOOK.md)
  # and it lives in the gitignored data/ folder.
  backend "local" {}

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
    google-beta = {
      source  = "hashicorp/google-beta"
      version = "~> 7.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

# The budget and quota APIs need to know which project the calls count against.
provider "google" {
  alias                 = "in_project"
  project               = var.project_id
  region                = var.region
  user_project_override = true
  billing_project       = var.project_id
}

provider "google-beta" {
  project               = var.project_id
  region                = var.region
  user_project_override = true
  billing_project       = var.project_id
}
