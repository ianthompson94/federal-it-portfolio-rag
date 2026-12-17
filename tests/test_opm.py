import duckdb
import pytest

from fitrag import load, opm

LISTING = [
    {"filename": "employment_202409_4", "version": 4, "current": True, "month": "09", "year": "2024"},
    {"filename": "employment_202410_3", "version": 3, "current": False, "month": "10", "year": "2024"},
    {"filename": "employment_202410_4", "version": 4, "current": True, "month": "10", "year": "2024"},
]


def test_only_current_versions_from_october_2024_on_are_used():
    assert [f["filename"] for f in opm.wanted(LISTING)] == ["employment_202410_4"]


def parquet(path, month="202410"):
    duckdb.execute(f"""copy (select * from (values
        ('HE', 'HHS', 'HE', 'HHS', '2210', '1', '{month}', '50-54'),
        ('HE', 'HHS', 'HE', 'HHS', '2210', '1', '{month}', '30-34'),
        ('HE', 'HHS', 'HE', 'HHS', '0610', '1', '{month}', '30-34'),
        ('VA', 'VA', 'VA', 'VA', '*', '1', '{month}', '30-34'))
        t(department_code, department, agency_code, agency, occupational_series_code, count,
          snapshot_yyyymm, age_bracket)) to '{path}' (format parquet)""")
    return path


def test_headcount_is_counted_by_agency_and_hidden_series_are_reported(tmp_path):
    rows = opm.headcount(parquet(tmp_path / "a.parquet"), "202410")
    assert rows == [
        {"month": "2024-10-31", "department_code": "HE", "department": "HHS", "agency_code": "HE",
         "agency": "HHS", "it_employees": "2", "all_employees": "3", "series_hidden": "0"},
        {"month": "2024-10-31", "department_code": "VA", "department": "VA", "agency_code": "VA",
         "agency": "VA", "it_employees": "0", "all_employees": "1", "series_hidden": "1"}]


def test_file_for_the_wrong_month_is_rejected(tmp_path):
    with pytest.raises(load.BadSnapshot):
        opm.headcount(parquet(tmp_path / "a.parquet", "202409"), "202410")


def test_no_individual_employee_columns_are_kept(tmp_path):
    rows = opm.headcount(parquet(tmp_path / "a.parquet"), "202410")
    assert not {"age_bracket", "annualized_adjusted_basic_pay"} & set(rows[0])


def test_agency_listed_under_two_departments_keeps_both_rows(tmp_path):
    f = tmp_path / "a.parquet"
    duckdb.execute(f"""copy (select * from (values
        ('HU', 'HUD', 'HU', 'HUD', '2210', '1', '202410'),
        ('No Data Reported', 'NO DATA REPORTED', 'HU', 'HUD', '2210', '1', '202410'))
        t(department_code, department, agency_code, agency, occupational_series_code, count,
          snapshot_yyyymm)) to '{f}' (format parquet)""")
    rows = [load.stamp(r, opm.KEY, "2026-01-01") for r in opm.headcount(f, "202410")]
    assert len({r["_record_key"] for r in rows}) == 2
