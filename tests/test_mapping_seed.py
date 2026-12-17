import csv
from collections import Counter
from pathlib import Path

SEED = Path(__file__).parents[1] / "evals/seeds/gao_27_108416_mapping.csv"


def rows():
    with SEED.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_seed_has_36_unique_investments():
    uiis = [r["uii"] for r in rows()]
    assert len(uiis) == len(set(uiis)) == 36


def test_milestone_1_group_is_9_hhs_and_6_va_investments():
    agencies = Counter(r["agency"] for r in rows())
    assert agencies["Department of Health and Human Services"] == 9
    assert agencies["Department of Veterans Affairs"] == 6


def test_every_feed_rating_was_on_file_by_april_30_2025():
    assert all(r["feed_rating_date"] <= "2025-04-30" for r in rows())


def test_hospital_quality_reporting_keeps_both_conflicting_ratings():
    conflicts = [r for r in rows() if r["conflict"] == "true"]
    assert [r["uii"] for r in conflicts] == ["009-000462734"]
    assert conflicts[0]["feed_rating"] == "3"
    assert conflicts[0]["feed_rating_date"] == "2021-10-01"
    assert conflicts[0]["gao_printed_cio_rating"] == "4"


def test_conflict_flag_is_true_exactly_when_ratings_differ():
    for r in rows():
        differs = r["feed_rating"] != r["gao_printed_cio_rating"]
        assert r["conflict"] == str(differs).lower(), r["uii"]
