import datetime as dt
import gzip
import json

import duckdb
import pytest

from fitrag import archive, load


@pytest.mark.parametrize("name,column", [
    ("currentUII", "current_uii"),
    ("previousUIIs", "previous_uiis"),
    ("contractPIID", "contract_piid"),
    ("FY2025 Internal Funding", "fy2025_internal_funding"),
    ("DODalternateBureauCode", "dod_alternate_bureau_code"),
    ("agencyCode(fromBudgetAccount)", "agency_code_from_budget_account"),
    ("scheduleVariance(days)", "schedule_variance_days"),
    ("costVariance($M)", "cost_variance_usd_m"),
    ("costVariance(%)", "cost_variance_pct"),
    ("ratedDate", "rated_date"),
])
def test_column_names_are_readable_sql_names(name, column):
    assert load.column_name(name) == column


def snapshot(root, date, **feeds):
    """Write a small archive folder in the same layout archive.run makes."""
    folder = root / date
    folder.mkdir(parents=True)
    entries = []
    for feed, text in feeds.items():
        path = folder / f"{feed}.csv"
        path.write_text(text)
        entries.append(archive.describe(path, "it_portfolio", feed, "CSV",
                                        archive.count_records(path, "CSV")))
    archive.write_manifest(folder, entries)
    return folder


def converted(folder, feed, tmp_path):
    out = tmp_path / f"{folder.name}-{feed}.json.gz"
    load.convert(folder, load.manifest(folder)[feed], "gs://b", out)
    with gzip.open(out, "rt") as f:
        return [json.loads(line) for line in f]


def test_every_row_traces_to_its_file_row_and_checksum(tmp_path):
    folder = snapshot(tmp_path, "2026-01-01", projects="agencyProjectId,projectName\nA,one\nB,two\n")
    rows = converted(folder, "projects", tmp_path)
    assert [r["_source_row"] for r in rows] == [1, 2]
    assert rows[0]["_source_uri"] == "gs://b/itdashboard/2026-01-01/projects.csv"
    assert rows[0]["_source_sha256"] == load.manifest(folder)["projects"]["sha256"]
    assert rows[0]["_snapshot_date"] == "2026-01-01" and rows[0]["_downloaded_at"]


def test_exact_duplicate_rows_are_all_kept_with_their_own_keys(tmp_path):
    folder = snapshot(tmp_path, "2026-01-01", contracts_report="currentUII,contractPIID\nA,1\nA,1\nA,2\n")
    rows = converted(folder, "contracts_report", tmp_path)
    assert len({r["_record_key"] for r in rows}) == 3


def test_repeated_id_is_an_error_not_a_silent_overwrite(tmp_path):
    folder = snapshot(tmp_path, "2026-01-01", projects="agencyProjectId,projectName\nA,one\nA,two\n")
    with pytest.raises(load.BadSnapshot):
        converted(folder, "projects", tmp_path)


def test_file_changed_after_archiving_is_refused(tmp_path):
    folder = snapshot(tmp_path, "2026-01-01", projects="agencyProjectId,projectName\nA,one\n")
    (folder / "projects.csv").write_text("agencyProjectId,projectName\nA,edited\n")
    with pytest.raises(load.BadSnapshot):
        converted(folder, "projects", tmp_path)


def test_folder_name_must_be_a_date(tmp_path):
    with pytest.raises(load.BadSnapshot):
        load.manifest(snapshot(tmp_path, "latest", projects="a\n1\n"))


def history(tmp_path, feed, *snapshots):
    con = duckdb.connect()
    con.execute("create schema raw")
    rows = []
    for date, text in snapshots:
        rows += converted(snapshot(tmp_path, date, **{feed: text}), feed, tmp_path)
    f = tmp_path / "all.json"
    f.write_text("\n".join(json.dumps(r) for r in rows))
    con.execute(f"create table raw.itdashboard_{feed} as select * from read_json('{f}', format='newline_delimited')")
    cur = con.execute(load.history_sql(f"raw.itdashboard_{feed}") + " order by _record_key, valid_from")
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


D1, D2, D3 = "2026-01-01", "2026-02-01", "2026-03-01"


def spans(rows, *cols):
    return [(*(r[c] for c in cols), str(r["valid_from"]), r["valid_to"] and str(r["valid_to"]), r["is_current"])
            for r in rows]


def test_unchanged_row_is_one_current_version(tmp_path):
    h = "agencyProjectId,projectStatus\nA,open\n"
    rows = history(tmp_path, "projects", (D1, h), (D2, h), (D3, h))
    assert spans(rows, "project_status") == [("open", D1, None, True)]


def test_changed_row_closes_the_old_version_and_opens_a_new_one(tmp_path):
    h = "agencyProjectId,projectStatus\nA,"
    rows = history(tmp_path, "projects", (D1, h + "open\n"), (D2, h + "done\n"), (D3, h + "done\n"))
    assert spans(rows, "project_status") == [("open", D1, D2, False), ("done", D2, None, True)]


def test_row_that_disappears_is_closed_and_a_return_is_a_new_version(tmp_path):
    h = "agencyProjectId,projectStatus\n"
    rows = history(tmp_path, "projects", (D1, h + "A,open\nB,open\n"), (D2, h + "B,open\n"),
                   (D3, h + "A,open\nB,open\n"))
    assert spans(rows, "agency_project_id") == [
        ("A", D1, D2, False), ("A", D3, None, True), ("B", D1, None, True)]


def test_one_of_two_duplicates_disappearing_closes_only_one(tmp_path):
    h = "currentUII,contractPIID\n"
    rows = history(tmp_path, "contracts_report", (D1, h + "A,1\nA,1\n"), (D2, h + "A,1\n"))
    assert sorted(r["is_current"] for r in rows) == [False, True]


def test_row_order_and_new_empty_columns_do_not_create_versions(tmp_path):
    rows = history(tmp_path, "projects",
                   (D1, "agencyProjectId,projectStatus\nA,open\nB,open\n"),
                   (D2, "agencyProjectId,projectStatus,extra\nB,open,\nA,open,\n"))
    assert len(rows) == 2 and all(r["is_current"] for r in rows)


class FakeBigQuery:
    """Records load jobs; a load replaces its whole partition, as BigQuery does."""

    project = "p"

    def __init__(self, drop_rows=0):
        self.partitions, self.queries, self.drop = {}, [], drop_rows

    def load_table_from_file(self, f, destination, job_config, **kw):
        assert job_config.write_disposition == "WRITE_TRUNCATE"
        n = len(gzip.decompress(f.read()).splitlines()) - self.drop
        self.partitions[destination] = n
        self.output_rows = n
        return self

    def query(self, sql, job_config):
        self.queries.append((sql, job_config))
        return self

    def result(self):
        return self

    def list_tables(self, dataset):
        return []


class FakeBucket:
    name = "b"

    def __init__(self):
        self.files = {}

    def blob(self, name):
        bucket = self

        class Blob:
            def exists(self):
                return name in bucket.files

            def reload(self):
                self.md5_hash = bucket.files[name]

            def upload_from_filename(self, path, if_generation_match=None):
                assert if_generation_match == 0
                bucket.files[name] = load.md5_base64(path)
        return Blob()


def test_loading_the_same_snapshot_twice_adds_nothing(tmp_path):
    folder = snapshot(tmp_path, D1, projects="agencyProjectId,projectStatus\nA,open\nB,open\n")
    client, bucket = FakeBigQuery(), FakeBucket()
    load.load_itdashboard(folder, client, bucket)
    first = (dict(client.partitions), dict(bucket.files))
    load.load_itdashboard(folder, client, bucket)
    assert (client.partitions, bucket.files) == first
    assert client.partitions == {"p.raw.itdashboard_projects$20260101": 2}


def test_row_count_that_differs_from_the_manifest_stops_the_load(tmp_path):
    folder = snapshot(tmp_path, D1, projects="agencyProjectId,projectStatus\nA,open\nB,open\n")
    with pytest.raises(load.BadSnapshot):
        load.load_itdashboard(folder, FakeBigQuery(drop_rows=1), FakeBucket())


def test_archived_file_in_the_bucket_is_never_replaced_with_different_content(tmp_path):
    folder = snapshot(tmp_path, D1, projects="agencyProjectId,projectStatus\nA,open\n")
    bucket = FakeBucket()
    bucket.files["itdashboard/2026-01-01/projects.csv"] = "something-else"
    with pytest.raises(load.BadSnapshot):
        load.load_itdashboard(folder, FakeBigQuery(), bucket)


def test_freshness_reports_newest_record_and_download_per_feed(tmp_path):
    con = duckdb.connect()
    con.execute("create schema raw")
    con.execute("""create table raw.itdashboard_projects as select date '2026-01-01' as _snapshot_date,
        timestamp '2026-01-01 05:00:00' as _downloaded_at, '2025-04-25 02:00:00' as updated_time""")
    con.execute("""create table raw.itdashboard_budget as select date '2026-01-01' as _snapshot_date,
        timestamp '2026-01-01 06:00:00' as _downloaded_at""")
    sql = load.freshness_sql({"raw.itdashboard_projects": "updated_time", "raw.itdashboard_budget": None})
    rows = con.execute(sql + " order by source").fetchall()
    assert [(r[0], r[3]) for r in rows] == [
        ("itdashboard_budget", None), ("itdashboard_projects", dt.date(2025, 4, 25))]


def derived(**kw):
    return {"month": "2024-10-31", "agency_code": "HE", "it_employees": "2", "_source_uri": "gs://b/x",
            "_source_sha256": "s", "_downloaded_at": "2026-01-01T00:00:00+00:00"} | kw


def test_counted_rows_trace_to_their_file_and_load_once(tmp_path):
    client = FakeBigQuery()
    for _ in range(2):
        load.load_rows(client, "opm_it_headcount", [derived(), derived(agency_code="VA")],
                       ("month", "agency_code"), D1)
    assert client.partitions == {"p.raw.opm_it_headcount$20260101": 2}


def test_counted_rows_with_a_repeated_key_are_refused():
    with pytest.raises(load.BadSnapshot):
        load.load_rows(FakeBigQuery(), "t", [derived(), derived()], ("month", "agency_code"), D1)


def test_revised_count_makes_a_new_version_but_a_new_file_alone_does_not(tmp_path):
    a = load.stamp(derived(), ("month", "agency_code"), D1)
    b = load.stamp(derived(_source_uri="gs://b/y", _source_sha256="t"), ("month", "agency_code"), D2)
    c = load.stamp(derived(it_employees="3"), ("month", "agency_code"), D2)
    assert a["_record_key"] == b["_record_key"] == c["_record_key"] == "2024-10-31|HE"
    assert a["_row_hash"] == b["_row_hash"] != c["_row_hash"]


def test_freshness_covers_every_raw_table_whichever_source_loaded_last():
    from types import SimpleNamespace as N
    client = FakeBigQuery()
    cols = {"itdashboard_projects": ["updated_time"], "opm_it_headcount": ["month"], "itdashboard_budget": ["x"]}
    client.list_tables = lambda ds: [N(table_id=t) for t in cols]
    client.get_table = lambda t: N(schema=[N(name=c) for c in cols[t.split(".")[-1]]])
    load.refresh_freshness(client)
    sql = client.queries[-1][0]
    assert all(t in sql for t in cols) and "max(month)" in sql and "max(updated_time)" in sql


def test_column_named_with_a_reserved_sql_word_is_refused():
    with pytest.raises(load.BadSnapshot):
        load.load_rows(FakeBigQuery(), "t", [derived(grouping="x")], ("month",), D1)
