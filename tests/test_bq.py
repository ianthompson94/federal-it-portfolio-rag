import re
from pathlib import Path

import pytest

from fitrag import bq

SRC = Path(__file__).parents[1] / "src"


class FakeClient:
    def query(self, sql, job_config):
        self.sql, self.config = sql, job_config
        return self


def test_every_query_carries_the_byte_limit():
    client = FakeClient()
    bq.run_query(client, "select 1")
    assert client.config.maximum_bytes_billed == bq.MAX_BYTES_BILLED == 1024**3


def test_a_caller_can_lower_the_limit_but_not_raise_it():
    client = FakeClient()
    bq.run_query(client, "select 1", max_bytes=1000)
    assert client.config.maximum_bytes_billed == 1000
    for bad in (bq.MAX_BYTES_BILLED + 1, 0, None):
        with pytest.raises(ValueError):
            bq.run_query(client, "select 1", max_bytes=bad)


def test_no_other_module_queries_bigquery_directly():
    direct = [p.name for p in SRC.rglob("*.py")
              if p.name != "bq.py" and re.search(r"\.query(_and_wait)?\(|bigquery\.Client", p.read_text())]
    assert direct == []


def test_history_rebuilds_have_their_own_higher_cap():
    client = FakeClient()
    bq.run_rebuild(client, "select 1")
    assert client.config.maximum_bytes_billed == bq.MAX_REBUILD_BYTES == 10 * 1024**3


def test_only_the_loader_may_use_the_rebuild_cap():
    users = {p.name for p in SRC.rglob("*.py") if "run_rebuild" in p.read_text()}
    assert users == {"bq.py", "load.py"}
