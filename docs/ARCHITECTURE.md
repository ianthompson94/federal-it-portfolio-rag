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
- **Workforce:** OPM publishes one row per employee. The files are archived as published, and only counts by agency and month reach BigQuery (`opm_it_headcount`, from October 2024). `it_employees` counts occupational series 2210. `series_hidden` counts employees whose series OPM withholds, so `it_employees` is a minimum. This matters most for VA, where about 1,200 employees are hidden against about 6,200 counted in October 2026. Sum by `agency_code` for agency totals: from October 2024 to March 2025, OPM lists about 400 HUD employees under a second, blank department.
- **Benchmarking:** `itdashboard_benchmarking` holds each agency's spending mix next to its peer group and the whole government. The site adds the agency being compared even when it is not in the group, so each group is downloaded with two different agencies and only those in both are kept.
- **Agency codes differ by source:** the IT Dashboard uses three digits (`009`), OPM uses letters (`HE`), and OPM splits Defense into several agencies. Joining them needs a crosswalk, which does not exist yet.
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
