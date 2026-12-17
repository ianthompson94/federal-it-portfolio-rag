"""IT Dashboard cost benchmarking: each agency's spending mix against its peer groups.

    GCP_PROJECT_ID=... uv run python -m fitrag.benchmarking data/raw/benchmarking/YYYY-MM-DD

The site offers one workbook per peer group and comparison agency, and lists the
comparison agency even when it is not in the group. Each group is downloaded with
two different comparison agencies; agencies in both workbooks are the real peers.
"""

import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zipfile import BadZipFile

import openpyxl

from fitrag import archive, load

SITE = "https://www.itdashboard.gov"
GROUPINGS = ("agency_size", "agency_business_function")
COMPARE = ("009", "006")
SHEETS = ["Cost Pools", "IT Towers", "DME and O&M", "Investment Type"]
KEY = ("peer_grouping", "peer_group_code", "agency_code", "category_type", "category")


def parse_subgroups(page):
    """Peer groups have one- or two-digit codes; agencies and "All" have three."""
    found = re.findall(r'value="(\d{1,2})"[^>]*>([^<]+)<', page)
    if not found:
        raise load.BadSnapshot("no peer groups found on the benchmarking page")
    return list(dict.fromkeys((code, html.unescape(name).strip()) for code, name in found))


def _ajax(grouping):
    headers = {"User-Agent": "Mozilla/5.0", "X-Requested-With": "XMLHttpRequest"}
    with urlopen(Request(f"{SITE}/benchmarking", headers=headers), timeout=60) as r:
        build_id = re.search(r'name="form_build_id"[^>]*value="([^"]+)"', r.read().decode())[1]
    body = urlencode({"grouping-dropdown": grouping, "subgroup-selected": "", "subject-agency-dropdown": "",
                      "form_build_id": build_id, "form_id": "benchmarking_form",
                      "_triggering_element_name": "grouping-dropdown", "_drupal_ajax": "1"}).encode()
    with urlopen(Request(f"{SITE}/benchmarking?ajax_form=1", body, headers), timeout=120) as r:
        return " ".join(c["data"] for c in json.load(r) if isinstance(c.get("data"), str))


def _read(path):
    try:
        with path.open("rb") as f:
            book = openpyxl.load_workbook(f, read_only=True)
            if book.sheetnames != SHEETS:
                raise load.BadSnapshot(f"{path.name} has sheets {book.sheetnames}")
            return [(s.title, n, (str(row[0]).zfill(3), *row[1:])) for s in book
                    for n, row in enumerate(s.iter_rows(min_row=2, values_only=True), 2) if row[0]]
    except BadZipFile as e:
        raise load.BadSnapshot(f"{path.name} is not a workbook") from e


def peer_rows(path, other):
    peers = {row[0] for _, _, row in _read(path)} & {row[0] for _, _, row in _read(other)}
    return [{"agency_code": r[0], "agency_name": r[1], "category_type": sheet, "category": r[3],
             "agency_percent": str(r[4]), "government_wide_percent": str(r[5]),
             "peer_group_percent": str(r[6]),
             "updated_time": datetime.strptime(r[7].strip(), "%m/%d/%Y").date().isoformat(),
             "_source_row": n}
            for sheet, n, r in _read(path) if r[0] in peers]


def save(folder):
    folder.mkdir(parents=True, exist_ok=True)
    groups, entries = [], []
    for grouping in GROUPINGS:
        for code, name in parse_subgroups(_ajax(grouping)):
            paths = []
            for agency in COMPARE:
                path = folder / f"{grouping}-{code}-{agency}.xlsx"
                if not path.exists():
                    partial = archive.fetch(f"{SITE}/ogpvp_download/xlsx/benchmarking/benchmarking?" + urlencode(
                        {"grouping": grouping, "sub_grouping": code, "subject_agency": agency}), path)
                    _read(partial)
                    partial.rename(path)
                entries.append(archive.describe(path, "benchmarking", path.stem, "XLSX", len(_read(path))))
                paths.append(path)
            groups.append((grouping, code, name, paths, entries[-2]))
    archive.write_manifest(folder, entries)
    return groups


def run(folder, client, bucket):
    folder = Path(folder)
    groups = save(folder)
    load.upload(folder, bucket, f"benchmarking/{folder.name}")
    rows = [{"peer_grouping": grouping, "peer_group_code": code, "peer_group": name} | row
            | {"_source_uri": f"gs://{bucket.name}/benchmarking/{folder.name}/{paths[0].name}",
               "_source_sha256": entry["sha256"], "_downloaded_at": entry["downloaded_at_utc"]}
            for grouping, code, name, paths, entry in groups for row in peer_rows(*paths)]
    load.load_rows(client, "itdashboard_benchmarking", rows, KEY, folder.name)
    load.refresh_freshness(client)


if __name__ == "__main__":
    run(sys.argv[1], *load.connect())
