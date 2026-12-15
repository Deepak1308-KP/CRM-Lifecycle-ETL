# Assignment requirement-to-deliverable checklist

Audit date: 2026-12-15. The assignment brief and supplied dictionary, lifecycle design, decisions, README, all `src/` modules, all test modules, and both SQL analytics files were reviewed. Final verification ran with business date 2026-11-16; successful MySQL run ID `2cd84624-0ead-4a91-837b-dd64d0e25924`.

| Requirement | Deliverable / evidence | Audit status |
|---|---|---|
| Explain lifecycle stages, entry/exit conditions, ownership, priority, and precedence | [`lifecycle_design.md`](lifecycle_design.md); implemented in `src/routing.py` | Present; precedence agrees with code, including high-severity tickets first and disqualification suppression behavior |
| State assumptions and questions without presenting them as confirmed policy | [`decisions.md`](decisions.md) | Present; assumptions are explicitly provisional and questions are listed |
| Extract all five CSVs as text and preserve raw values | `src/extract.py`, `src/clean.py` | Present; `*_original` values are retained |
| Validate and normalize email, phone, date, amount, country, status; keep field-level rejects | `src/clean.py`, `tests/test_extract_clean.py` | Present; tests cover required normalization and invalid cases |
| Detect lead duplicate candidates; merge only approved pairs; preserve crosswalk/audit | `src/deduplicate.py`, `src/load.py`, `tests/test_deduplicate.py` | Present; no approved merge is configured by default |
| Deduplicate activities and quarantine orphan children without guessing | `src/deduplicate.py`, `src/quarantine.py`, `tests/test_deduplicate.py` | Present; duplicates and orphan references are audited |
| Score each canonical lead explainably, excluding future activity | `src/scoring.py`, `tests/test_scoring.py` | Present; weights and cutoffs are provisional |
| Route every canonical lead once to the documented team/stage | `src/routing.py`, `tests/test_routing.py` | Present; routing coverage and reconciliation are validated |
| Load relational MySQL tables transactionally and idempotently; preserve snapshots | `src/schema.py`, `src/load.py`, `tests/test_load.py` | Present; actual MySQL integration tests are part of the suite |
| Orchestrate full ETL, run status, guardrails, failures, and exports | `src/pipeline.py`, `src/main.py`, `tests/test_pipeline.py` | Present; exact CLI documented in README and runbook |
| Produce one team queue plus suppressed leads and rejects | `src/queues.py`, `tests/test_queues.py`, `output/*.csv` | Present; queue and reject totals are reconciled |
| Answer all five analytics questions with executable MySQL SQL and actual results | [`../sql/analytics.sql`](../sql/analytics.sql), [`../sql/analytics_results.md`](../sql/analytics_results.md) | Present; all five queries executed successfully against the final verified MySQL snapshot and matched the recorded results |
| Document setup, execution, operations, architecture, and limitations | [`../README.md`](../README.md), [`production_runbook.md`](production_runbook.md) | Present; updated for current implementation |
| Keep credentials and supplied source files out of public submissions | `.gitignore`, `.env.example` | `.env` ignored; raw CSVs now ignored. `.env.example` has placeholders only. A tracked-file/secret scan is unavailable because no `.git` directory exists |
| Private GitHub submission and repository state | Git repository metadata | **Manual item outstanding:** no `.git` directory exists here, so branch, remote, status, tracked files, and repository visibility cannot be verified. User will handle private repository submission |
| Final tests, pipeline, MySQL counts, queues, reconciliation, and analytics | Pytest, CLI run, warehouse queries, output CSVs | Verified: 67 tests passed; final run SUCCESS; 259 leads scored/routed; 247 actionable + 12 suppressed; 70 field rejects + 9 orphan rows = 79; all five analytics queries executed |

## Verified sample-run reconciliation

For the supplied 2026-11-16 dataset, the expected reconciliations are:

- 259 canonical leads = 259 scores = 259 routing records.
- 247 actionable queue records + 12 suppressed leads = 259 canonical leads.
- 70 field rejects + 9 orphan child records = 79 exported reject rows.
- Activities: 963 input = 951 valid + 6 exact duplicates + 6 orphans.
- Opportunities: 99 input = 99 valid.
- Orders: 68 input = 66 valid + 2 orphans.
- Tickets: 82 input = 81 valid + 1 orphan.

These values are not substitutes for the final runtime checks; see the Phase 12 completion report and refresh this section if the verified run differs.
