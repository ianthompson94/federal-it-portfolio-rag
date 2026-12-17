import openpyxl
import pytest

from fitrag import benchmarking, load

FORM = """<input name="form_build_id" value="b1" />
<select name="grouping-dropdown"><option value="">x</option><option value="agency_size">Size</option></select>
<option value="000">All</option><option value="1">&gt; $2,000m</option><option value="08">Health</option>
<select name="subject-agency-dropdown"><option value="005">Agriculture</option></select>"""


def test_peer_groups_are_read_from_the_form_without_agencies_or_all():
    assert benchmarking.parse_subgroups(FORM) == [("1", "> $2,000m"), ("08", "Health")]


def workbook(path, *agencies, sheets=("Cost Pools", "IT Towers", "DME and O&M", "Investment Type")):
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name in sheets:
        s = book.create_sheet(name)
        s.append(["agencyCode", "agencyName", "agencyAbbreviation", "costPool", "costPoolPercent",
                  "governmentWidePercent", "peerGroupPercent", "updatedTime"])
        for a in agencies:
            s.append([a, f"Dept {a}", a, "Telecom", 100.0, 5.09, 5.52, " 09/11/2024 "])
    book.save(path)
    return path


def test_agency_added_only_for_comparison_is_not_listed_as_a_peer(tmp_path):
    a = workbook(tmp_path / "a.xlsx", "024", "009")
    b = workbook(tmp_path / "b.xlsx", "024", "006")
    rows = benchmarking.peer_rows(a, b)
    assert {r["agency_code"] for r in rows} == {"024"}
    assert rows[0] == {
        "agency_code": "024", "agency_name": "Dept 024", "category_type": "Cost Pools",
        "category": "Telecom", "agency_percent": "100", "government_wide_percent": "5.09",
        "peer_group_percent": "5.52", "updated_time": "2024-09-11", "_source_row": 2}


def test_workbook_with_missing_sheets_is_rejected(tmp_path):
    a = workbook(tmp_path / "a.xlsx", "024", sheets=("Cost Pools",))
    with pytest.raises(load.BadSnapshot):
        benchmarking.peer_rows(a, a)


def test_error_text_instead_of_a_workbook_is_rejected(tmp_path):
    f = tmp_path / "a.xlsx"
    f.write_text("No data")
    with pytest.raises(load.BadSnapshot):
        benchmarking.peer_rows(f, f)


def test_agency_codes_are_three_digit_text_even_when_excel_stores_numbers(tmp_path):
    a = workbook(tmp_path / "a.xlsx", 184, 5)
    b = workbook(tmp_path / "b.xlsx", "184", "005")
    assert {r["agency_code"] for r in benchmarking.peer_rows(a, b)} == {"184", "005"}
