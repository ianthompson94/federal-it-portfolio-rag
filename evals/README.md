# Evals

`seeds/gao_27_108416_mapping.csv` is the starting point for the GAO-to-investment mapping (item 2): 36 investments outside Defense and Transportation. Social Security's Benefits Modernization is left out because it was not found in the feed.

- Ratings run from 1 (high risk) to 5 (low risk).
- `feed_*` columns are the latest rating dated on or before 2025-04-30 in the CIO Evaluation History feed, downloaded 2026-12-16.
- `gao_printed_cio_rating` is the April 2025 CIO rating as printed by GAO.
- `conflict` marks rows where those two disagree. Both values are kept.
- `hand_checked` is `false` until item 2 checks the row against GAO's official PDF.
