"""Runs the history SQL on real BigQuery with inline rows: 0 bytes billed, nothing stored.

Skipped unless FITRAG_LIVE_PROJECT is set.
"""

import os

import pytest

from fitrag import bq, load

PROJECT = os.environ.get("FITRAG_LIVE_PROJECT")


@pytest.mark.skipif(not PROJECT, reason="FITRAG_LIVE_PROJECT is not set")
def test_history_sql_gives_the_same_answer_on_bigquery():
    rows = """with t as (
      select date '2026-01-01' as _snapshot_date, 'A' as _record_key, 'h1' as _row_hash, 'open' as status union all
      select date '2026-02-01', 'A', 'h2', 'done' union all
      select date '2026-03-01', 'A', 'h2', 'done' union all
      select date '2026-01-01', 'B', 'h3', 'open' union all
      select date '2026-03-01', 'B', 'h3', 'open')"""
    job = bq.run_query(bq.make_client(PROJECT),
                       f"{rows} select * from ({load.history_sql('t')}) order by _record_key, valid_from")
    got = [(r._record_key, r.status, str(r.valid_from), r.valid_to and str(r.valid_to), r.is_current)
           for r in job.result()]
    assert got == [
        ("A", "open", "2026-01-01", "2026-02-01", False), ("A", "done", "2026-02-01", None, True),
        ("B", "open", "2026-01-01", "2026-02-01", False), ("B", "open", "2026-03-01", None, True)]
    assert not job.total_bytes_billed
