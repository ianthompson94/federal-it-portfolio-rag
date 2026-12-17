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
- **History:** every source loads as dated snapshots with SCD2-style history (each row records when it was valid). Every row traces to its source file.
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
