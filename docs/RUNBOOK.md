# Runbook

## Local checks

```bash
uv run ruff check . && uv run pytest
```

## Terraform

State, the real `terraform.tfvars` and saved plans hold the billing account id. They live in `data/terraform/` of the main checkout, which is gitignored and must be backed up. Run from `terraform/`, with `TFDATA` set to that folder's absolute path:

```bash
terraform init -backend-config="path=$TFDATA/terraform.tfstate"
```

```bash
terraform plan -var-file="$TFDATA/terraform.tfvars" -out="$TFDATA/plan.tfplan"
```

```bash
terraform apply "$TFDATA/plan.tfplan"
```

On a brand-new project, an apply can fail because Google's service accounts and permissions take a few minutes to appear. Wait, plan again and apply again.

## Archive and load the IT Dashboard feeds

```bash
uv run python -m fitrag.archive data/raw/itdashboard/$(date -u +%F)
```

```bash
GCP_PROJECT_ID=your-project uv run python -m fitrag.load data/raw/itdashboard/YYYY-MM-DD
```

Workforce counts and benchmarking download and load in one step each:

```bash
GCP_PROJECT_ID=your-project uv run python -m fitrag.opm data/raw/opm $(date -u +%F)
```

```bash
GCP_PROJECT_ID=your-project uv run python -m fitrag.benchmarking data/raw/benchmarking/$(date -u +%F)
```

A load copies the files to the raw bucket, replaces that snapshot's partition in each `raw` table, and rebuilds the `history` tables and the `ops.source_freshness` view. Running it twice gives the same result. It stops if a file changed since it was archived or a row count is off.

## Billing was cut off

The `billing-cutoff` function unlinks billing when the month's actual spend reaches the budget. Every service in the project stops, and Google may delete some resources if billing stays off.

1. Find what spent the money in Cloud Billing reports, filtered to this project.
2. Fix it, or raise `monthly_budget_usd`. If spend is still at or over the budget, the next budget message cuts billing off again.
3. Relink the billing account to the project by hand in the Cloud Console.
4. Run `terraform plan` and check what is missing before applying.

## Daily query limit was reached

BigQuery refuses queries until the quota resets at midnight Pacific time. Raise `daily_query_limit_gib` only if the usage was legitimate.
