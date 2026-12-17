"""Monthly headcount of federal IT specialists (series 2210) by agency, from OPM.

    GCP_PROJECT_ID=... uv run python -m fitrag.opm data/raw/opm YYYY-MM-DD

OPM's files have one row per employee. They are archived as published, and only
counts by agency reach BigQuery. Files are kept once in data/raw/opm/files, since
a revised month gets a new version number; each snapshot has its own manifest.
"""

import calendar
import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen

import duckdb

from fitrag import archive, load

API = "https://data.opm.gov/api/v1/files/employment"
FIRST_MONTH = "202410"  # start of FY2025, the year of the GAO comparison
KEY = ("month", "department_code", "agency_code")


def wanted(listing):
    return sorted((f for f in listing if f["current"] and f["year"] + f["month"] >= FIRST_MONTH),
                  key=lambda f: f["filename"])


def headcount(path, yyyymm):
    rows = duckdb.connect().execute("""
        select department_code, department, agency_code, agency,
            coalesce(sum(cast(count as int)) filter (occupational_series_code = '2210'), 0),
            sum(cast(count as int)),
            coalesce(sum(cast(count as int)) filter (occupational_series_code = '*'
                or occupational_series_code is null), 0),
            min(snapshot_yyyymm), max(snapshot_yyyymm)
        from read_parquet(?) group by all order by agency_code, department_code""", [str(path)]).fetchall()
    if not rows or any(r[7:] != (yyyymm, yyyymm) for r in rows):
        raise load.BadSnapshot(f"{path.name} is empty or not for {yyyymm}")
    year, month = int(yyyymm[:4]), int(yyyymm[4:])
    end = f"{year}-{month:02}-{calendar.monthrange(year, month)[1]}"
    return [{"month": end, "department_code": r[0], "department": r[1], "agency_code": r[2],
             "agency": r[3], "it_employees": str(r[4]), "all_employees": str(r[5]),
             "series_hidden": str(r[6])} for r in rows]


def save(root, snapshot):
    """Archive the current files. Returns (manifest entry, path, yyyymm) for each month."""
    folder, files = root / snapshot, root / "files"
    folder.mkdir(parents=True, exist_ok=True)
    files.mkdir(exist_ok=True)
    with urlopen(Request(f"{API}?current=true", headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
        listing = wanted(json.load(r))
    saved = []
    for f in listing:
        path = files / f"{f['filename']}.parquet"
        yyyymm = f["year"] + f["month"]
        if not path.exists():
            partial = archive.fetch(f"{API}/{f['year']}/{f['month']}/{f['version']}/download", path)
            headcount(partial, yyyymm)  # rejects an incomplete or wrong file
            partial.rename(path)
        records = duckdb.connect().execute("select count(*) from read_parquet(?)", [str(path)]).fetchone()[0]
        saved.append((archive.describe(path, "opm", f["filename"], "PARQUET", records), path, yyyymm))
        print(f["filename"], records, flush=True)
    archive.write_manifest(folder, [entry for entry, _, _ in saved])
    return saved


def run(root, snapshot, client, bucket):
    root = Path(root)
    saved = save(root, snapshot)
    load.upload(root / "files", bucket, "opm/files")
    load.upload(root / snapshot, bucket, f"opm/{snapshot}")
    rows = [row | {"_source_uri": f"gs://{bucket.name}/opm/files/{path.name}",
                   "_source_sha256": entry["sha256"], "_downloaded_at": entry["downloaded_at_utc"]}
            for entry, path, yyyymm in saved for row in headcount(path, yyyymm)]
    load.load_rows(client, "opm_it_headcount", rows, KEY, snapshot)
    load.refresh_freshness(client)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], *load.connect())
