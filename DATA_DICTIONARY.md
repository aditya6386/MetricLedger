# Data Dictionary

All tables defined in [sql/schema.sql](sql/schema.sql) and populated by [sql/summary_tables.sql](sql/summary_tables.sql).

## Raw OLTP Tables

### `users`
- **Grain:** One row per registered platform account (`candidate` or `employer`).
- **Primary Key:** `user_id`
- **Foreign Keys:** None

| Column | Type | Nullable | Description |
| --- | --- | --- | --- |
| `user_id` | `INTEGER` | No | Unique account identifier. |
| `email` | `TEXT` | Yes (gated) | User email; checked for null/empty values and case-insensitive uniqueness by `checks.sql`. |
| `user_role` | `TEXT` | No | Account type: `candidate` or `employer`. |
| `country` | `TEXT` | No | ISO-3166 alpha-2 country code. |
| `acquisition_channel` | `TEXT` | No | Signup attribution channel (`direct`, `organic`, `paid_search`, `referral`, `social`). |
| `signup_date` | `DATE` | No | UTC signup date (`YYYY-MM-DD`). |

### `jobs`
- **Grain:** One row per job listing posted by an employer.
- **Primary Key:** `job_id`
- **Foreign Keys:** `employer_id -> users(user_id)`

| Column | Type | Nullable | Description |
| --- | --- | --- | --- |
| `job_id` | `INTEGER` | No | Unique job posting identifier. |
| `employer_id` | `INTEGER` | No | Employer account ID in `users`. |
| `title` | `TEXT` | No | Job title. |
| `department` | `TEXT` | No | Functional department (`Data`, `Engineering`, `Product`, `Design`). |
| `location_type` | `TEXT` | No | Work arrangement (`remote`, `hybrid`, `onsite`). |
| `salary_min` | `INTEGER` | Yes | Minimum annual base salary in USD. |
| `salary_max` | `INTEGER` | Yes | Maximum annual base salary in USD. |
| `status` | `TEXT` | No | Posting state (`open`, `paused`, `closed`). |
| `posted_at` | `TIMESTAMP` | No | UTC creation timestamp (ISO-8601). |

### `applications`
- **Grain:** One row per job application submission event/record (may contain duplicate `(user_id, job_id)` rows in raw landing before validation/deduplication).
- **Primary Key:** `application_id`
- **Foreign Keys:** `user_id -> users(user_id)`, `job_id -> jobs(job_id)`

| Column | Type | Nullable | Description |
| --- | --- | --- | --- |
| `application_id` | `INTEGER` | No | Surrogate application record identifier. |
| `user_id` | `INTEGER` | Yes (gated) | Candidate account ID in `users`. |
| `job_id` | `INTEGER` | Yes (gated) | Target posting ID in `jobs`. |
| `stage` | `TEXT` | No | Pipeline stage (`submitted`, `screening`, `interview`, `offer`, `hired`, `rejected`). |
| `applied_at` | `TIMESTAMP` | No | UTC submission timestamp (ISO-8601). |
| `updated_at` | `TIMESTAMP` | No | UTC last stage update timestamp (ISO-8601). |

### `events`
- **Grain:** One row per raw clickstream/tracking event (may contain producer retries or null keys before validation/deduplication).
- **Primary Key:** `event_id`
- **Foreign Keys:** `user_id -> users(user_id)`, `job_id -> jobs(job_id)`

| Column | Type | Nullable | Description |
| --- | --- | --- | --- |
| `event_id` | `INTEGER` | No | Surrogate event identifier. |
| `user_id` | `INTEGER` | Yes (gated) | Actor account ID in `users`. |
| `job_id` | `INTEGER` | Yes | Optional job ID in `jobs` (`NULL` for `page_view` events). |
| `session_id` | `TEXT` | Yes | Client session identifier. |
| `event_type` | `TEXT` | Yes (gated) | Funnel event (`page_view`, `job_view`, `apply_start`, `apply_submit`). |
| `source_channel` | `TEXT` | No | Traffic source channel. |
| `event_ts` | `TIMESTAMP` | Yes (gated) | UTC event timestamp (ISO-8601). |

### `subscriptions`
- **Grain:** One row per SaaS billing subscription.
- **Primary Key:** `subscription_id`
- **Foreign Keys:** `user_id -> users(user_id)`

| Column | Type | Nullable | Description |
| --- | --- | --- | --- |
| `subscription_id` | `INTEGER` | No | Unique subscription identifier. |
| `user_id` | `INTEGER` | Yes (gated) | Account ID in `users`. |
| `plan_tier` | `TEXT` | No | Plan tier (`starter`, `growth`, `enterprise`). |
| `monthly_amount_usd` | `NUMERIC(10, 2)` | No | Recurring monthly billing amount in USD. |
| `status` | `TEXT` | No | Subscription state (`active`, `canceled`, `past_due`). |
| `started_at` | `DATE` | No | Subscription start date (`YYYY-MM-DD`). |
| `ended_at` | `DATE` | Yes | Cancellation end date (`YYYY-MM-DD`), if canceled. |

---

## Canonical Deduplication Rules

Summary SQL applies deterministic `ROW_NUMBER()` deduplication before aggregation:
- **Events:** Partitioned by `(user_id, COALESCE(job_id, -1), event_type, event_ts)` ordered by `event_id ASC`, keeping `rn = 1`. Rows with null `user_id`, `event_type`, `event_ts`, or orphan foreign keys are excluded.
- **Applications:** Partitioned by `(user_id, job_id)` ordered by `updated_at DESC, application_id DESC`, keeping `rn = 1` (the latest canonical stage per candidate-job pair). Rows with null keys or orphan foreign keys are excluded.

---

## Summary Tables

### `daily_funnel_summary`
- **Grain:** One row per calendar date (`metric_date`) observed across deduplicated events or applications.
- **Primary Key:** `metric_date`

| Column | Type | Formula / Definition |
| --- | --- | --- |
| `metric_date` | `DATE` | `substr(event_ts, 1, 10)` / `substr(applied_at, 1, 10)` (`YYYY-MM-DD`). |
| `unique_job_viewers` | `INTEGER` | `COUNT(DISTINCT CASE WHEN event_type = 'job_view' THEN user_id END)` on `deduped_events`. |
| `total_job_views` | `INTEGER` | `SUM(CASE WHEN event_type = 'job_view' THEN 1 ELSE 0 END)` on `deduped_events`. |
| `unique_applicants` | `INTEGER` | `COUNT(DISTINCT user_id)` on `deduped_applications` grouped by `substr(applied_at, 1, 10)`. |
| `total_applications` | `INTEGER` | `COUNT(*)` on `deduped_applications` grouped by `substr(applied_at, 1, 10)`. |
| `hired_applications` | `INTEGER` | `SUM(CASE WHEN stage = 'hired' THEN 1 ELSE 0 END)` on `deduped_applications` grouped by `substr(applied_at, 1, 10)`. |
| `view_to_apply_rate` | `NUMERIC(6, 4)` | `ROUND(COALESCE(CAST(unique_applicants AS REAL) / NULLIF(unique_job_viewers, 0), 0.0), 4)`. |
| `hire_rate` | `NUMERIC(6, 4)` | `ROUND(COALESCE(CAST(hired_applications AS REAL) / NULLIF(total_applications, 0), 0.0), 4)`. |
| `applications_dod_delta` | `INTEGER` | `total_applications - LAG(total_applications) OVER (ORDER BY metric_date)` (`NULL` on first date). |
| `rolling_7d_applications` | `INTEGER` | `SUM(total_applications) OVER (ORDER BY metric_date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)`. |
| `cumulative_applications` | `INTEGER` | `SUM(total_applications) OVER (ORDER BY metric_date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)`. |
| `refreshed_at` | `TIMESTAMP` | `CURRENT_TIMESTAMP` at summary refresh time. |

### `monthly_cohort_summary`
- **Grain:** One row per `(cohort_month, activity_month)` pair where `activity_month >= cohort_month`.
- **Primary Key:** `(cohort_month, activity_month)`

| Column | Type | Formula / Definition |
| --- | --- | --- |
| `cohort_month` | `TEXT` | `substr(signup_date, 1, 7)` (`YYYY-MM`) for valid users (`email IS NOT NULL AND signup_date IS NOT NULL`). |
| `activity_month` | `TEXT` | Calendar month (`YYYY-MM`) from observed signups, events, applications, or subscriptions. |
| `months_since_signup` | `INTEGER` | `(activity_year - cohort_year) * 12 + (activity_month_num - cohort_month_num)`. |
| `cohort_size` | `INTEGER` | `COUNT(*)` of valid users in `cohort_month`. |
| `active_users` | `INTEGER` | Distinct users from `cohort_month` with at least one deduplicated event or application in `activity_month`. |
| `retained_applicants` | `INTEGER` | Distinct users from `cohort_month` with at least one deduplicated application in `activity_month`. |
| `cohort_applications` | `INTEGER` | Count of deduplicated applications with `substr(applied_at, 1, 7) = activity_month` for users in `cohort_month`. |
| `cohort_hires` | `INTEGER` | Count of deduplicated applications with `stage = 'hired'` applied in `activity_month` for users in `cohort_month`. |
| `active_paid_users` | `INTEGER` | Distinct users in `cohort_month` with an active subscription in `activity_month`. |
| `cohort_mrr_usd` | `NUMERIC(12, 2)` | `ROUND(COALESCE(SUM(monthly_amount_usd), 0.0), 2)` over active subscriptions in `activity_month` (`started_at <= activity_month` and not canceled before/during `activity_month`). |
| `retention_rate` | `NUMERIC(6, 4)` | `ROUND(COALESCE(CAST(active_users AS REAL) / NULLIF(cohort_size, 0), 0.0), 4)`. |
| `cumulative_cohort_applications` | `INTEGER` | `SUM(cohort_applications) OVER (PARTITION BY cohort_month ORDER BY activity_month ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)`. |
| `mrr_mom_delta_usd` | `NUMERIC(12, 2)` | `ROUND(cohort_mrr_usd - LAG(cohort_mrr_usd) OVER (PARTITION BY cohort_month ORDER BY activity_month), 2)` (`NULL` when `months_since_signup = 0`). |
| `refreshed_at` | `TIMESTAMP` | `CURRENT_TIMESTAMP` at summary refresh time. |
