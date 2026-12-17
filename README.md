# MetricLedger

MetricLedger is a SQL-first analytics pipeline and data quality gate for a job-board and SaaS talent marketplace. It enforces canonical metric definitions in idempotent summary tables and blocks publication whenever raw OLTP tables contain null keys, orphan foreign keys, duplicate rows, or missing date partitions.

## Problem

Reporting dashboards commonly drift when ad-hoc queries duplicate joins across clickstream events, applications, and billing tables or silently aggregate malformed ingestion records. MetricLedger separates raw landing tables from pre-aggregated reporting tables, gates refreshes behind automated SQL integrity checks, and computes all KPIs in one idempotent SQL layer.

## Architecture & Schema

- **Raw OLTP tables** ([sql/schema.sql](sql/schema.sql)): `users`, `jobs`, `applications`, `events`, `subscriptions` with primary/foreign key definitions and query indexes.
- **Summary tables** ([sql/summary_tables.sql](sql/summary_tables.sql)):
  - `daily_funnel_summary`: daily job views, applicants, applications, hires, conversion rates, `LAG()` day-over-day delta, 7-day rolling `SUM() OVER`, and cumulative totals.
  - `monthly_cohort_summary`: monthly signup cohorts with retention rates, cumulative cohort applications, active paid users, MRR, and month-over-month MRR deltas without application-subscription join fan-out.
- **Integrity gate** ([sql/checks.sql](sql/checks.sql), [src/checks.py](src/checks.py)): validates null keys, orphan foreign keys, natural-key duplicates, and continuous daily event date partitions before summary tables refresh.
- **Pipeline CLI** ([src/pipeline.py](src/pipeline.py)): initializes the database, seeds sample data (including intentional dirty edge cases), runs validation gates, filters caught anomalies, and refreshes summary tables.

Full table grains, keys, and formulas are documented in [DATA_DICTIONARY.md](DATA_DICTIONARY.md).

## Usage

Run the full pipeline (seeds raw data with intentional dirty edge cases, catches them via `checks.sql`, filters invalid rows, re-validates, and publishes summary tables):

```bash
python3 -m src.pipeline run --db data/metric_ledger.sqlite
```

Verify that strict gating aborts before touching summary tables when dirty rows are present:

```bash
python3 -m src.pipeline run --strict --db data/metric_ledger_strict.sqlite
```

Run individual pipeline stages:

```bash
python3 -m src.pipeline init --db data/metric_ledger.sqlite
python3 -m src.pipeline seed --db data/metric_ledger.sqlite --include-dirty
python3 -m src.pipeline check --db data/metric_ledger.sqlite
python3 -m src.pipeline clean --db data/metric_ledger.sqlite
python3 -m src.pipeline refresh --db data/metric_ledger.sqlite
python3 -m src.pipeline show --db data/metric_ledger.sqlite
```

Run the test suite:

```bash
pytest -v
```

## Sample Output

```text
Seeded raw tables: {'users': 20, 'jobs': 8, 'subscriptions': 7, 'applications': 22, 'events': 348}
Integrity Check Results:
  [PASS] null_user_keys: 0 violation(s)
  [PASS] null_application_keys: 0 violation(s)
  [FAIL] null_event_keys: 1 violation(s)
         -> key=9001 (missing user_id, event_type, or event_ts)
  ...
  [FAIL] orphan_application_jobs: 1 violation(s)
         -> key=9001 (job_id=99999 missing from jobs)
  ...
  [FAIL] duplicate_applications: 1 violation(s)
         -> key=6:102 (duplicate_count=2)
  [FAIL] duplicate_events: 1 violation(s)
         -> key=5:-1:page_view:2026-10-25T08:10:00Z (duplicate_count=2)
  [PASS] missing_event_date_partitions: 0 violation(s)
Gate status: FAILED (4 failed check(s), 4 total violation(s))

Filtered caught dirty rows: {'users': 0, 'jobs': 0, 'subscriptions': 0, 'applications': 2, 'events': 2}
...
Gate status: PASSED (0 failed check(s), 0 total violation(s))

Daily Funnel Summary (latest rows):
  date       | viewers | apps | hires | conv_rate | dod_delta | roll_7d | cum_apps
  2026-12-08 |       4 |    1 |     0 |    0.2500 |        +1 |       6 |       15
  2026-12-09 |       4 |    1 |     1 |    0.2500 |        +0 |       6 |       16
  2026-12-10 |       4 |    1 |     0 |    0.2500 |        +0 |       6 |       17
  2026-12-11 |       3 |    0 |     0 |    0.0000 |        -1 |       5 |       17
  2026-12-12 |       4 |    1 |     0 |    0.2500 |        +1 |       5 |       18
  2026-12-13 |       4 |    1 |     0 |    0.2500 |        +0 |       5 |       19
  2026-12-14 |       4 |    1 |     0 |    0.2500 |        +0 |       6 |       20

Monthly Cohort Summary:
  cohort  | activity | month_n | size | active | apps | mrr_usd | retention | mrr_delta
  2026-10 | 2026-10  |       0 |    8 |      6 |    3 |  677.00 |    0.7500 |         -
  2026-10 | 2026-11  |       1 |    8 |      6 |    2 |  677.00 |    0.7500 |     +0.00
  2026-10 | 2026-12  |       2 |    8 |      6 |    2 |  648.00 |    0.7500 |    -29.00
  2026-11 | 2026-11  |       0 |    7 |      5 |    3 |  677.00 |    0.7143 |         -
  2026-11 | 2026-12  |       1 |    7 |      2 |    2 |  677.00 |    0.2857 |     +0.00
  2026-12 | 2026-12  |       0 |    5 |      5 |    8 |   29.00 |    1.0000 |         -
```
