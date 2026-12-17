"""The only way this project queries BigQuery, so every query has a spending limit."""

from google.cloud import bigquery

LOCATION = "us-central1"  # matches the datasets in terraform/data.tf
MAX_BYTES_BILLED = 1024**3  # 1 GiB per query
MAX_REBUILD_BYTES = 10 * 1024**3


def run_query(client, sql, params=(), max_bytes=MAX_BYTES_BILLED):
    if not max_bytes or not 0 < max_bytes <= MAX_BYTES_BILLED:
        raise ValueError(f"max_bytes must be between 1 and {MAX_BYTES_BILLED}")
    return _query(client, sql, params, max_bytes)


def run_rebuild(client, sql):
    """For the loader only: a history rebuild reads every snapshot of a table."""
    return _query(client, sql, (), MAX_REBUILD_BYTES)


def _query(client, sql, params, max_bytes):
    config = bigquery.QueryJobConfig(
        maximum_bytes_billed=max_bytes, query_parameters=list(params), use_legacy_sql=False
    )
    return client.query(sql, job_config=config)


def make_client(project):
    return bigquery.Client(project=project, location=LOCATION)
