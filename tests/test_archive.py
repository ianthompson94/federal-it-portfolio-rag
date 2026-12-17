import csv
import os

import pytest

from fitrag import archive

FORM = """
<select name="domain"><option value="">x</option><option value="it_portfolio">IT</option></select>
<select name="it_portfolio"><option value="" selected>Select</option>
<option value="projects">Projects</option><option value="cio_evaluation_history">CIO</option></select>
<select name="web_metric"><option value="webmetrics_https">Web Security</option></select>
<input type="hidden" name="form_build_id" value="form-abc" />
"""


def test_feed_list_comes_from_the_live_form_so_new_feeds_are_not_missed():
    form = archive.parse_form(FORM)
    assert form.build_id == "form-abc"
    assert form.feeds == [
        ("it_portfolio", "projects"),
        ("it_portfolio", "cio_evaluation_history"),
        ("web_metric", "webmetrics_https"),
    ]


def test_form_without_feeds_is_an_error():
    with pytest.raises(archive.BadDownload):
        archive.parse_form("<html>maintenance</html>")


def test_html_error_page_is_rejected(tmp_path):
    f = tmp_path / "x"
    f.write_text("<!DOCTYPE html><html>Sorry</html>")
    for kind in ("CSV", "JSON"):
        with pytest.raises(archive.BadDownload):
            archive.count_records(f, kind)


def test_truncated_json_is_rejected(tmp_path):
    f = tmp_path / "x.json"
    f.write_text('[{"a": 1}, {"a": ')
    with pytest.raises(archive.BadDownload):
        archive.count_records(f, "JSON")


def test_csv_row_cut_off_midway_is_rejected(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text('a,b,c\n1,2,3\n4,5')
    with pytest.raises(archive.BadDownload):
        archive.count_records(f, "CSV")


def test_csv_records_with_line_breaks_in_comments_count_once(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text('a,b\n1,"two\nlines"\n2,x\n')
    assert archive.count_records(f, "CSV") == 2


def test_manifest_has_date_size_and_checksum(tmp_path):
    f = tmp_path / "projects.csv"
    f.write_text("a\n1\n")
    entry = archive.describe(f, "it_portfolio", "projects", "CSV", 1)
    archive.write_manifest(tmp_path, [entry])
    row = next(csv.DictReader((tmp_path / "MANIFEST.csv").open()))
    assert row["status"] == "ok" and row["records"] == "1" and row["bytes"] == "4"
    assert len(row["sha256"]) == 64 and row["downloaded_at_utc"].endswith("+00:00")


def test_existing_archive_is_never_overwritten(tmp_path):
    (tmp_path / "MANIFEST.csv").write_text("x")
    with pytest.raises(FileExistsError):
        archive.run(tmp_path)


def test_json_records_are_found_inside_the_datafeed_wrapper(tmp_path):
    f = tmp_path / "x.json"
    f.write_text('{"DataFeed": {"rawData": [{"a": 1}, {"a": 2}]}}')
    assert archive.count_records(f, "JSON") == 2


def test_feeds_in_a_domain_the_site_switched_off_are_marked_not_offered():
    html = FORM.replace("</select>", '<option value="it_portfolio">IT</option></select>', 1)
    assert archive.parse_form(html).domains == ["it_portfolio"]


def test_recheck_accepts_a_complete_download_and_keeps_its_original_time(tmp_path):
    (tmp_path / "projects.csv").write_text("a\n1\n")
    partial = tmp_path / "projects.json.partial"
    partial.write_text('{"DataFeed": {"rawData": [{"a": 1}]}}')
    os.utime(partial, (1_700_000_000, 1_700_000_000))
    ok = archive.describe(tmp_path / "projects.csv", "it_portfolio", "projects", "CSV", 1)
    failed = {"domain": "it_portfolio", "feed": "projects", "format": "JSON",
              "status": "failed", "error": "x"}
    archive.write_manifest(tmp_path, [ok, failed])
    entries = archive.recheck(tmp_path)
    assert [e["status"] for e in entries] == ["ok", "ok"]
    assert entries[1]["downloaded_at_utc"] == "2023-11-14T22:13:20+00:00"
    assert (tmp_path / "projects.json").exists() and not partial.exists()


def test_csv_and_json_with_different_counts_are_reported():
    entries = [{"feed": "p", "status": "ok", "records": 1}, {"feed": "p", "status": "ok", "records": 2}]
    assert archive.count_mismatches(entries) == ["p"]
