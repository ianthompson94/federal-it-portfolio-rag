"""Save a raw, dated copy of every IT Dashboard data feed (CSV and JSON).

    uv run python -m fitrag.archive data/raw/itdashboard/YYYY-MM-DD
    uv run python -m fitrag.archive --recheck data/raw/itdashboard/YYYY-MM-DD
"""

import csv
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlencode
from urllib.request import Request, urlopen

URL = "https://www.itdashboard.gov/data-feeds"
GOVERNMENT_WIDE = "000"
FEED_SELECTS = ("it_portfolio", "web_metric")
FIELDS = [
    "domain", "feed", "format", "status", "file", "downloaded_at_utc",
    "records", "bytes", "sha256", "error",
]


class BadDownload(Exception):
    """The response is not a complete feed file."""


class Form(NamedTuple):
    build_id: str
    feeds: list[tuple[str, str]]
    domains: list[str]


class _FormParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.select = None
        self.build_id = ""
        self.feeds = []
        self.domains = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "select":
            self.select = a.get("name")
        elif tag == "option" and self.select == "domain" and a.get("value"):
            if a["value"] not in self.domains:
                self.domains.append(a["value"])
        elif tag == "option" and self.select in FEED_SELECTS and a.get("value"):
            self.feeds.append((self.select, a["value"]))
        elif tag == "input" and a.get("name") == "form_build_id":
            self.build_id = a.get("value", "")

    def handle_endtag(self, tag):
        if tag == "select":
            self.select = None


def parse_form(html):
    parser = _FormParser()
    parser.feed(html)
    if not parser.feeds or not parser.build_id:
        raise BadDownload("no feeds found on the data feeds page")
    return Form(parser.build_id, parser.feeds, parser.domains)


def count_records(path, kind):
    """Return the record count, or raise BadDownload if the file is not complete."""
    with path.open("rb") as f:
        head = f.read(512).lstrip(b"\xef\xbb\xbf \r\n\t")
    if not head or head.startswith(b"<"):
        raise BadDownload("empty response or a web page instead of data")
    if kind == "JSON":
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as e:
            raise BadDownload(f"incomplete JSON: {e}") from e
        while isinstance(data, dict):
            data = next((v for v in data.values() if isinstance(v, (dict, list))), None)
        if not isinstance(data, list):
            raise BadDownload("JSON has no list of records")
        return len(data)
    csv.field_size_limit(10**9)
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        width = len(next(reader))
        n = 0
        for row in reader:
            if not row:
                continue
            if len(row) != width:
                raise BadDownload(f"record {n + 1} has {len(row)} of {width} columns")
            n += 1
    return n


def describe(path, domain, feed, kind, records):
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return {
        "domain": domain, "feed": feed, "format": kind, "status": "ok", "file": path.name,
        "downloaded_at_utc": datetime.fromtimestamp(
            path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"),
        "records": records, "bytes": path.stat().st_size, "sha256": digest, "error": "",
    }


def write_manifest(folder, entries):
    with (folder / "MANIFEST.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, FIELDS, restval="", lineterminator="\n")
        writer.writeheader()
        writer.writerows(entries)


def not_offered(domain, feed, kind):
    return {"domain": domain, "feed": feed, "format": kind, "status": "not offered",
            "error": "listed on the page, but the site does not accept requests for it"}


def count_mismatches(entries):
    """Feeds whose CSV and JSON hold different numbers of records."""
    counts = {}
    for e in entries:
        if e["status"] == "ok":
            counts.setdefault(e["feed"], set()).add(int(e["records"]))
    return [feed for feed, seen in counts.items() if len(seen) > 1]


def recheck(folder):
    """Check an archive again, accepting downloads an earlier version wrongly rejected."""
    folder = Path(folder)
    with (folder / "MANIFEST.csv").open(encoding="utf-8", newline="") as f:
        entries = list(csv.DictReader(f))
    for i, e in enumerate(entries):
        path = folder / f"{e['feed']}.{e['format'].lower()}"
        partial = path.with_name(path.name + ".partial")
        if e["status"] == "ok":
            records = count_records(path, e["format"])
            with path.open("rb") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            if digest != e["sha256"] or records != int(e["records"]):
                raise BadDownload(f"{path.name} changed since it was archived")
        elif e["status"] == "failed" and partial.exists():
            try:
                records = count_records(partial, e["format"])
            except BadDownload as err:
                e["error"] = f"BadDownload: {err}"
                continue
            partial.rename(path)
            entries[i] = describe(path, e["domain"], e["feed"], e["format"], records)
    write_manifest(folder, entries)
    return entries


def fetch(url, path):
    """Download to a partial file first, so a broken download never looks complete."""
    partial = path.with_name(path.name + ".partial")
    with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=600) as response:
        with partial.open("wb") as out:
            while chunk := response.read(1 << 20):
                out.write(chunk)
    return partial


def _get(data=None):
    return urlopen(Request(URL, data=data, headers={"User-Agent": "Mozilla/5.0"}), timeout=600)


def download(path, form, domain, feed, kind):
    body = urlencode({
        "domain": domain, "it_portfolio": "", "web_metric": "", domain: feed,
        "agency[]": GOVERNMENT_WIDE, "agency_dummy": "", "op": kind,
        "form_build_id": form.build_id, "form_id": "data_feeds_form",
    }).encode()
    with _get(body) as response, path.open("wb") as out:
        while chunk := response.read(1 << 20):
            out.write(chunk)


def run(folder, attempts=3):
    folder = Path(folder)
    if (folder / "MANIFEST.csv").exists():
        raise FileExistsError(f"{folder} already holds an archive")
    folder.mkdir(parents=True, exist_ok=True)
    with _get() as response:
        form = parse_form(response.read().decode("utf-8"))
    entries = []
    for domain, feed in form.feeds:
        for kind in ("CSV", "JSON"):
            if domain not in form.domains:
                entries.append(not_offered(domain, feed, kind))
                write_manifest(folder, entries)
                continue
            path = folder / f"{feed}.{kind.lower()}"
            partial = path.with_name(path.name + ".partial")
            for attempt in range(1, attempts + 1):
                try:
                    download(partial, form, domain, feed, kind)
                    records = count_records(partial, kind)
                    partial.rename(path)
                    entry = describe(path, domain, feed, kind, records)
                    break
                except (BadDownload, OSError, ValueError, csv.Error) as e:
                    entry = {"domain": domain, "feed": feed, "format": kind,
                             "status": "failed", "error": f"{type(e).__name__}: {e}"[:300]}
                    if attempt < attempts:
                        time.sleep(5 * attempt)
            entries.append(entry)
            write_manifest(folder, entries)
            print(feed, kind, entry["status"], entry.get("records", ""), entry.get("bytes", ""),
                  entry["error"], flush=True)
    return entries


if __name__ == "__main__":
    results = recheck(sys.argv[2]) if sys.argv[1] == "--recheck" else run(sys.argv[1])
    mismatched = count_mismatches(results)
    print("count mismatches:", mismatched or "none")
    sys.exit(bool(mismatched) or any(e["status"] == "failed" for e in results))
