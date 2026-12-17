"""Load archived snapshots into BigQuery. Run directly, this loads the IT Dashboard feeds.

    uv run python -m fitrag.load data/raw/itdashboard/YYYY-MM-DD

Raw tables keep every row of every snapshot as text, plus lineage columns. Each
load replaces only its own snapshot's partition, so a reload adds nothing.
History and freshness are rebuilt from the raw tables.
"""

import base64
import csv
import gzip
import hashlib
import json
import os
import re
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

from google.cloud import bigquery

from fitrag import bq

# Feeds with one unique id per row. In the others, a row's identity is its content.
KEYS = {
    "it_portfolio": "currentUII",
    "projects": "agencyProjectId",
    "performance": "metricAgencyId",
    "performance_actual": "metricActualAgencyId",
}
LINEAGE = {
    "_snapshot_date": "DATE", "_source_uri": "STRING", "_source_sha256": "STRING",
    "_source_row": "INT64", "_downloaded_at": "TIMESTAMP", "_record_key": "STRING",
    "_row_hash": "STRING",
}
# BigQuery's reserved words: as column names they would need quoting in every query.
RESERVED = set("""all and any array as asc assert_rows_modified at between by case cast collate
contains create cross cube current default define desc distinct else end enum escape except exclude
exists extract false fetch following for from full group grouping groups hash having if ignore in
inner intersect interval into is join lateral left like limit lookup merge natural new no not null
nulls of on or order outer over partition preceding proto qualify range recursive respect right
rollup rows select set some struct tablesample then to treat true unbounded union unnest using when
where window with within""".split())
# Rows counted from a whole file have no single source row number.
REQUIRED = LINEAGE.keys() - {"_source_row"}
# The column that says how recent a row is, in order of preference.
DATE_COLUMNS = ("updated_time", "month")
SQL = Path(__file__).parents[2] / "sql"


class BadSnapshot(Exception):
    """The snapshot cannot be loaded without losing or misplacing data."""


def column_name(name):
    name = name.replace("$M", "_usd_m").replace("%", "_pct")
    name = re.sub(r"^DOD(?=[a-z])", "dod_", name)
    name = re.sub(r"UIIs\b", "_uiis", name)
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def manifest(folder):
    """The CSV feeds that downloaded completely, by name."""
    try:
        date.fromisoformat(folder.name)
    except ValueError as e:
        raise BadSnapshot(f"{folder.name} is not a snapshot date") from e
    with (folder / "MANIFEST.csv").open(encoding="utf-8", newline="") as f:
        entries = list(csv.DictReader(f))
    failed = [e["feed"] for e in entries if e["status"] == "failed"]
    if failed:
        raise BadSnapshot(f"incomplete archive: {failed}")
    return {e["feed"]: e for e in entries if e["status"] == "ok" and e["format"] == "CSV"}


def _digest(path, algorithm):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, algorithm)


def _row_hash(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def md5_base64(path):
    return base64.b64encode(_digest(path, "md5").digest()).decode()


def convert(folder, entry, bucket_uri, out):
    """Write one feed as gzipped JSON lines with lineage. Returns its data columns."""
    path = folder / entry["file"]
    if _digest(path, "sha256").hexdigest() != entry["sha256"]:
        raise BadSnapshot(f"{path.name} changed since it was archived")
    csv.field_size_limit(10**9)
    key, seen = KEYS.get(entry["feed"]), Counter()
    with path.open(encoding="utf-8-sig", newline="") as f, gzip.open(out, "wt", encoding="utf-8") as g:
        reader = csv.DictReader(f)
        columns = {c: column_name(c) for c in reader.fieldnames}
        if len(set(columns.values())) != len(columns):
            raise BadSnapshot(f"{path.name} has columns that clash after renaming")
        for n, row in enumerate(reader, 1):
            data = {columns[c]: v for c, v in row.items() if v != ""}
            row_hash = _row_hash(data)
            identity = row[key] if key else row_hash
            seen[identity] += 1
            if key and (not identity or seen[identity] > 1):
                raise BadSnapshot(f"{path.name} row {n}: {key} is empty or repeated")
            data |= {
                "_snapshot_date": folder.name,
                "_source_uri": f"{bucket_uri}/itdashboard/{folder.name}/{path.name}",
                "_source_sha256": entry["sha256"],
                "_source_row": n,
                "_downloaded_at": entry["downloaded_at_utc"],
                "_record_key": identity if key else f"{row_hash}-{seen[identity]}",
                "_row_hash": row_hash,
            }
            g.write(json.dumps(data) + "\n")
    return list(columns.values())


def stamp(row, key, snapshot):
    """Add the snapshot, key and content hash to one row that already names its source file."""
    data = {c: v for c, v in row.items() if not c.startswith("_") and v not in (None, "")}
    return data | {c: v for c, v in row.items() if c.startswith("_")} | {
        "_snapshot_date": snapshot,
        "_record_key": "|".join(row[k] for k in key),
        "_row_hash": _row_hash(data),
    }


def load_rows(client, table, rows, key, snapshot):
    """Load rows worked out from source files, such as counts, identified by `key`."""
    stamped = [stamp(row, key, snapshot) for row in rows]
    if not stamped or len({r["_record_key"] for r in stamped}) != len(stamped):
        raise BadSnapshot(f"{table}: no rows, or a repeated {'|'.join(key)}")
    columns = [c for c in rows[0] if not c.startswith("_")]
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "rows.json.gz"
        with gzip.open(out, "wt", encoding="utf-8") as g:
            g.writelines(json.dumps(r) + "\n" for r in stamped)
        load_table(client, table, columns, out, snapshot, len(stamped))


def load_table(client, table, columns, rows_file, snapshot, expected):
    """Replace one snapshot's partition of a raw table, then rebuild its history."""
    if clash := RESERVED & set(columns):
        raise BadSnapshot(f"{table}: {clash} are reserved words in BigQuery")
    config = bigquery.LoadJobConfig(
        source_format="NEWLINE_DELIMITED_JSON",
        write_disposition="WRITE_TRUNCATE",
        schema_update_options=["ALLOW_FIELD_ADDITION"],
        time_partitioning=bigquery.TimePartitioning(field="_snapshot_date"),
        schema=[bigquery.SchemaField(c, "STRING") for c in columns]
        + [bigquery.SchemaField(c, t, mode="REQUIRED" if c in REQUIRED else "NULLABLE")
           for c, t in LINEAGE.items()],
    )
    with rows_file.open("rb") as f:
        job = client.load_table_from_file(
            f, f"{client.project}.raw.{table}${snapshot.replace('-', '')}", job_config=config)
        job.result()
    if job.output_rows != expected:
        raise BadSnapshot(f"{table}: loaded {job.output_rows} of {expected} rows")
    bq.run_rebuild(client, f"create or replace table `{client.project}.history.{table}` as\n"
                           f"{history_sql(f'`{client.project}.raw.{table}`')}").result()
    print(table, job.output_rows, "rows loaded", flush=True)


def upload(folder, bucket, prefix):
    """Copy a folder's files to the bucket. Existing files must be identical."""
    for path in sorted(p for p in folder.iterdir() if p.is_file()):
        name = f"{prefix}/{path.name}"
        blob = bucket.blob(name)
        if not blob.exists():
            blob.upload_from_filename(str(path), if_generation_match=0)
        blob.reload()
        if blob.md5_hash != md5_base64(path):
            raise BadSnapshot(f"gs://{bucket.name}/{name} differs from the local file")


def history_sql(table):
    return (SQL / "history.sql").read_text().replace("{table}", table)


def freshness_sql(tables):
    """Newest record and download date per table and snapshot."""
    return "\nunion all\n".join(
        f"select '{table.split('.')[-1].strip('`')}' as source, _snapshot_date as snapshot_date, "
        f"max(_downloaded_at) as downloaded_at, "
        f"{f'cast(substr(max({column}), 1, 10) as date)' if column else 'cast(null as date)'} "
        f"as newest_record_date, count(*) as records from {table} group by _snapshot_date"
        for table, column in tables.items()
    )


def refresh_freshness(client):
    """Point ops.source_freshness at every raw table that exists."""
    tables = {}
    for item in client.list_tables(f"{client.project}.raw"):
        name = f"{client.project}.raw.{item.table_id}"
        columns = {f.name for f in client.get_table(name).schema}
        tables[f"`{name}`"] = next((c for c in DATE_COLUMNS if c in columns), None)
    if tables:
        bq.run_query(client, f"create or replace view `{client.project}.ops.source_freshness` as\n"
                             f"{freshness_sql(tables)}").result()


def load_itdashboard(folder, client, bucket):
    folder = Path(folder)
    feeds = manifest(folder)
    upload(folder, bucket, f"itdashboard/{folder.name}")
    for feed, entry in feeds.items():
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "rows.json.gz"
            columns = convert(folder, entry, f"gs://{bucket.name}", out)
            load_table(client, f"itdashboard_{feed}", columns, out, folder.name, int(entry["records"]))
    refresh_freshness(client)


def connect():
    from google.cloud import storage

    project = os.environ["GCP_PROJECT_ID"]
    return bq.make_client(project), storage.Client(project).bucket(f"{project}-raw")


if __name__ == "__main__":
    load_itdashboard(sys.argv[1], *connect())
