# 0003: Three evidence sources, and conflicts are shown

**Status:** accepted, 2026-12-16

**Decision:**
- The "why" in a showcase answer draws on the CIO comment (ratings feed), GAO's reasoning (GAO-27-108416 text) and project-level schedule and cost variance (Projects feed).
- If all three are thin for an investment, the answer says no specific reason is documented.
- Each rating is shown with its date.
- When sources disagree, the answer shows both values and their sources.

**Why:** Many CIO comments are one line, such as "No change for April rating." A model asked for a reason would be tempted to invent one.

**Known conflict:** for Hospital Quality Reporting 2.0, the feed's latest rating by April 30, 2025 is Medium (2021-10-01), while GAO prints Moderately Low for April 2025. Both are stored, GAO's is cited for April 2025, and the eval set tests that the app surfaces the conflict.

**Limit:** variance shows how a project performed. It does not prove why GAO or the CIO chose a rating, and answers must not claim it does.
