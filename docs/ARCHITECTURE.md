# Architecture

Planned design for milestone 1. Nothing below is deployed yet; [STATUS](STATUS.md) says what exists.

```
IT Dashboard feeds ─┐
GAO reports ────────┼─> raw archive ─> BigQuery (dated snapshots, lineage)
OPM workforce data ─┘                       │
                                            ├─ text-to-SQL ───────────────┐
question ─> router ─────────────────────────┤                             ├─> answer + citations + SQL
                                            └─ keyword + vector ─> RRF ───┘
```

- **Store:** BigQuery is the only database: tables, document chunks and embeddings. All infrastructure is Terraform, in its own GCP project.
- **Datasets:** `raw` keeps every row of every snapshot as text, with the source file, row number, checksum and download time. `history` has one row per version of a record (`valid_from`, `valid_to`, `is_current`), rebuilt from `raw`. `ops` reports freshness per source.
- **Identity:** four feeds have a unique id per row (`KEYS` in `src/fitrag/load.py`), so a change closes one version and opens the next. In the others a row is identified by its content, so an edit shows as one row ending and another starting. Exact duplicates are kept.
- **Search:** keyword ranking (BM25 in SQL) and vector search run separately and are merged with our own Reciprocal Rank Fusion. See [ADR 0001](adr/0001-ga-only-own-hybrid-search.md).
- **Answers:** see [ADR 0003](adr/0003-evidence-and-conflicts.md).
- **Models:** Gemini, plus Gemma as the open model for ablations.
- **App:** Cloud Run, scaling to zero, with rate limits and canned example questions.
- **Spending:** see [ADR 0002](adr/0002-spending-protection.md).

## Folders

| Folder | Holds |
|---|---|
| `terraform/` | All GCP setup |
| `src/fitrag/` | Ingest, retrieval, router, app |
| `sql/` | Table definitions and queries |
| `evals/` | Questions, labels, results |
| `data/` | Raw downloads, gitignored |
