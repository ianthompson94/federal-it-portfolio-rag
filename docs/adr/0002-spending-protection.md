# 0002: Three layers of spending protection

**Status:** accepted, 2026-12-16

**Decision:** A separate GCP project with:
1. A budget alert that triggers a function to disable billing.
2. A BigQuery custom daily query quota on the project.
3. `maximum_bytes_billed` on every query the app runs.

Item 1 builds all three before any paid work. Item 8 tests all three.

**Why:** Budgets only send alerts, and billing data arrives late, so the billing cutoff can overshoot. The quota and the per-query limit act sooner.

**Consequence:** Triggering the cutoff takes the demo down until billing is turned back on by hand.
