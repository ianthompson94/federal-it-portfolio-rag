# federal-it-portfolio-rag

Ask questions about federal IT investments and get an answer with its citations and the SQL behind it. Every source is real federal data; there is no synthetic layer.

**Status:** milestone 1 in progress. There is no demo and there are no results yet. See [docs/STATUS.md](docs/STATUS.md).

## The showcase question

> Which investments did the CIO rate low risk that GAO flagged as riskier, and why?

Answering it takes structured data (ratings, schedule and cost variance) and documents (GAO audit reports). A router picks text-to-SQL, hybrid document search, or both.

The "why" uses three kinds of evidence: the CIO's own comment, GAO's reasoning, and project-level schedule and cost variance. If all three are thin, the answer says no specific reason is documented.

## Data sources

| Source | Used for | Data freshness |
|---|---|---|
| [IT Dashboard data feeds](https://www.itdashboard.gov/data-feeds) | Ratings, projects, contracts, costs | Recorded per snapshot from item 1 |
| [GAO-27-108416](https://www.gao.gov/products/gao-27-108416) | Primary showcase document and eval ground truth | Published October 2026; compares April 2025 ratings |
| [GAO-16-494](https://www.gao.gov/products/gao-16-494) | Searchable document only, not joined to ratings | Published June 2016 |
| [OPM Federal Workforce Data](https://data.opm.gov) | IT specialist (2210) headcount by agency | Recorded per snapshot from item 1 |

OMB announced in April 2026 that it was taking steps to sunset the IT Dashboard, so raw copies are archived before any modeling.

## Setup

```bash
uv sync
git config core.hooksPath .githooks
```

## Test

```bash
uv run ruff check .
uv run pytest
```

The pre-push hook runs both, plus a [gitleaks](https://github.com/gitleaks/gitleaks) secret scan when it is installed.

## Related work

[thom5710/federal-it-risk](https://github.com/thom5710/federal-it-risk) does a statistical analysis of the same data, testing whether CIO ratings predict project overruns. It has no RAG, router or evals.
