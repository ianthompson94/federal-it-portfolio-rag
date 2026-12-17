# 0001: Generally available features only, with our own hybrid search

**Status:** accepted, 2026-12-16

**Decision:** Use only generally available GCP features. Do not use BigQuery's preview hybrid search mode. Run keyword search and vector search separately and merge them with our own Reciprocal Rank Fusion (RRF).

**Why:** A public demo should not depend on a preview feature that can change. Separate paths can also be scored alone, which the ablations need.

**Consequence:** RRF needs two ranked lists, and BigQuery's `SEARCH` function returns matches without a rank. We compute a BM25 keyword score in SQL. Item 5 confirms this against current documentation before building.
