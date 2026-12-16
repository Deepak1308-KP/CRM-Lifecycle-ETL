# CRM Lifecycle ETL production runbook

This runbook covers the current MySQL/PyMySQL pipeline implementation. Lifecycle and scoring policies remain provisional as recorded in [`decisions.md`](decisions.md).

## 1. Prerequisites and environment

- Windows host with the project checked out in a private location and Python installed.
- MySQL 8 database reachable from the task account.
- Project virtual environment installed from `requirements.txt`.
- `.env` in the project root. It is local-only and excluded from Git.

Required `.env` values:

| Variable | Description |
|---|---|
| `MYSQL_HOST` | MySQL server host name or address |
| `MYSQL_PORT` | MySQL port, usually `3306` |
| `MYSQL_USER` | Database user with schema/table read and write privileges |
| `MYSQL_PASSWORD` | Password for that database user |
| `MYSQL_DATABASE` | Warehouse database name |

Optional values:

| Variable | Default | Description |
|---|---|---|
| `BUSINESS_AS_OF_DATE` | `2026-11-16` | Business date, `YYYY-MM-DD` |
| `ROUTING_VERSION` | `routing-v1` | Routing snapshot version |
| `SCORING_VERSION` | `scoring-v1` | Scoring snapshot version |
| `MAX_ROW_COUNT_CHANGE_PCT` | `0.50` | Maximum relative source-row-count change from prior successful run, as a decimal fraction |
| `MAX_REJECTION_RATE` | `0.20` | Maximum (field rejects + orphan rows) / total input rows, as a decimal fraction |

The 50% and 20% guardrails are provisional defaults. The first successful run establishes the row-count baseline. Missing inputs, zero-row inputs, exceeded thresholds, failed row reconciliation, and failed lead score/routing coverage stop the run.

## 2. Nightly Windows Task Scheduler setup

Create a daily task (for example, 2:00 AM), select **Run whether user is logged on or not** if that matches your service-account policy, and use the Windows account that has access to the workspace, output/log directories, and MySQL.

For a moving business date based on the Windows local date, set:

- **Program/script:** `powershell.exe`
- **Arguments:** `-NoProfile -ExecutionPolicy Bypass -Command "$env:BUSINESS_AS_OF_DATE=(Get-Date -Format yyyy-MM-dd); Set-Location 'D:\crm-lifecycle-etl-assignment'; & '.\.venv\Scripts\python.exe' -m src.main; exit $LASTEXITCODE"`
- **Start in:** `D:\crm-lifecycle-etl-assignment`

For a fixed reproducible date instead, use the venv Python as the program, set the working directory to the project root, and add `-m src.main --as-of-date 2026-11-16` as arguments. An explicit CLI date overrides `BUSINESS_AS_OF_DATE`.

Test the task action interactively under the same account before enabling the schedule. Ensure the account can read `data/raw/` and `.env`, and write `logs/` and `output/`.

## 3. Exact execution command

From the project root with the virtual environment active:

```powershell
python -m src.main --as-of-date 2026-11-16
```

Use the scheduled PowerShell wrapper above for a moving daily date. To run an alternate rule snapshot manually:

```powershell
python -m src.main --as-of-date 2026-11-16 --routing-version routing-v2 --scoring-version scoring-v2
```

Only introduce a new version after reviewing and documenting the corresponding rule change.

## 4. Monitoring and suspicious-run detection

The pipeline emits stage start/success/failure and duration records to `logs/pipeline.log`. `logs/pipeline_runs.jsonl` contains one final JSON record per invocation with run ID, start/end timestamps, duration, source/output/loaded/rejected counts, status, and failed stage. Generated queue counts and reconciliation are also in `output/pipeline_reconciliation.json`.

The Django Admin ETL trigger invokes the same `src.pipeline.run_pipeline` implementation. The trigger is a synchronous API request and is protected by Admin role authorization. Both the CLI and API acquire the MySQL advisory lock `crm_lifecycle_etl_pipeline` for the run; a concurrent invocation is rejected and recorded as failed instead of overlapping a warehouse load. The Admin UI reads the same ETL run table and the sanitized tail of `logs/pipeline.log`.

Inspect recent MySQL runs with:

```sql
SELECT run_id, started_at, finished_at, business_as_of_date,
       rule_version, scoring_version, source_row_counts,
       loaded_row_counts, rejected_row_counts, run_status, error_details
FROM etl_runs
ORDER BY started_at DESC
LIMIT 20;
```

Investigate any `FAILED` or unexpectedly long-running `STARTED` run, non-null `error_details`, missing `finished_at`, sharp input count changes, zero input counts, a rejection rate above the agreed threshold, a mismatch between source rows and transformed rows, or incomplete scores/routes/queue reconciliation. The implementation records failures before the load in MySQL when the database is reachable; if connectivity is unavailable, rely on the local run JSONL/log.

Successful-run monitoring should verify:

- 259 scored leads and 259 routed leads for the supplied snapshot.
- Queue records plus suppressed leads equal canonical leads.
- Per-child source rows reconcile to valid, duplicate, and orphan rows.
- The sum of field rejects and orphan rows equals `rejects.csv` rows.
- Loaded MySQL counts match the pipeline reconciliation report.

## 5. Safe reruns and history

1. Save the failed run ID, status, failing stage, and error text from the JSONL or `etl_runs`.
2. Correct the input delivery, MySQL availability/permissions, or approved quality threshold issue. Do not edit raw data in place as a recovery shortcut; ask for a corrected extract when the source is wrong. If a concurrent-run rejection occurs, wait for the active invocation to finish and confirm its final run status before retrying.
3. Run the exact same business date and routing/scoring versions after correction. The database upserts source/fact rows and the same date/version classification key, so it does not create duplicate facts or duplicate same-snapshot scores/routes. Each attempt has its own `etl_runs.run_id`.
4. Verify a new `SUCCESS` run and repeat the count/reconciliation checks before relying on the CSV queues.

MySQL data rows are inserted/updated inside one transaction. A warehouse load error rolls back that transaction and logs `FAILED`. The run remains `STARTED` during post-load CSV generation; if export or final reconciliation fails, the complete load is retained but the run is finalized `FAILED` so it is not treated as a successful pipeline result. Generated CSVs are current-run outputs and are overwritten on a successful rerun; historical classification snapshots remain in MySQL.

## 6. Routing/scoring version changes

Keep `routing-v1` and `scoring-v1` associated with the current documented implementation. For a logic change:

1. Confirm or explicitly record the business decision in `decisions.md` and update `lifecycle_design.md` if routing behavior changes.
2. Change the corresponding code/configuration and tests.
3. Assign a new version (for example, `routing-v2`) with `ROUTING_VERSION` / `SCORING_VERSION` or the CLI options.
4. Run and reconcile the new version. Snapshot keys include business date and version, preserving prior rows; do not delete or repurpose older versions.
5. Update analytics snapshot filters and results only after executing the queries for the intended snapshot.

Changing a rule without changing its version is not an acceptable history-preserving procedure.

## 7. Recovery for missing inputs and quality failures

- **Missing source file:** Check the expected filename and delivery location under `data/raw/`. Restore or re-export the missing source, then rerun. The pipeline stops before cleaning/loading.
- **Unexpected zero-row file:** Confirm the source extract date, permissions, header, and whether the source system intentionally returned no records. The current policy treats zero rows in any of the five files as suspicious; do not bypass it without an approved change.
- **Row-count change above 50%:** Compare the current source export with the previous successful baseline in `etl_runs.source_row_counts`. Confirm whether the difference is a valid business change or truncated/partial delivery. Adjust the threshold only after investigation and approval; record the reason.
- **Rejection/orphan rate above 20%:** Inspect `rejects.csv`, `quarantine_records`, and the source IDs/reasons. Correct source or identity mapping through the approved upstream process. Do not attach orphan children to a guessed lead.
- **Reconciliation failure:** Preserve the run ID and error, inspect the relevant stage log, and correct the underlying input/transformation issue. The run is stopped rather than exporting an apparently complete queue.
- **MySQL connection/load failure:** Verify `.env` values and connectivity. A load transaction rolls back on failure. Retry only after the cause is resolved; do not manually delete historical snapshots to make a rerun pass.

All numerical thresholds and business lifecycle criteria remain provisional pending Furnishka confirmation. Consult [`decisions.md`](decisions.md) for owner questions and known limitations.
