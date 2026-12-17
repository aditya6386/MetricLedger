-- check: null_user_keys | error | Users must have a non-empty email and signup_date
SELECT
    CAST(user_id AS TEXT) AS violation_key,
    'missing email or signup_date' AS detail
FROM users
WHERE email IS NULL
   OR TRIM(email) = ''
   OR signup_date IS NULL;

-- check: null_application_keys | error | Applications must have non-null user_id, job_id, and applied_at
SELECT
    CAST(application_id AS TEXT) AS violation_key,
    'missing user_id, job_id, or applied_at' AS detail
FROM applications
WHERE user_id IS NULL
   OR job_id IS NULL
   OR applied_at IS NULL;

-- check: null_event_keys | error | Events must have non-null user_id, event_type, and event_ts
SELECT
    CAST(event_id AS TEXT) AS violation_key,
    'missing user_id, event_type, or event_ts' AS detail
FROM events
WHERE user_id IS NULL
   OR event_type IS NULL
   OR event_ts IS NULL;

-- check: null_subscription_keys | error | Subscriptions must have non-null user_id and started_at
SELECT
    CAST(subscription_id AS TEXT) AS violation_key,
    'missing user_id or started_at' AS detail
FROM subscriptions
WHERE user_id IS NULL
   OR started_at IS NULL;

-- check: orphan_job_employers | error | Jobs must reference an existing employer in users
SELECT
    CAST(j.job_id AS TEXT) AS violation_key,
    'employer_id=' || CAST(j.employer_id AS TEXT) || ' missing from users' AS detail
FROM jobs j
LEFT JOIN users u
    ON j.employer_id = u.user_id
WHERE u.user_id IS NULL;

-- check: orphan_application_users | error | Applications must reference an existing user
SELECT
    CAST(a.application_id AS TEXT) AS violation_key,
    'user_id=' || CAST(a.user_id AS TEXT) || ' missing from users' AS detail
FROM applications a
LEFT JOIN users u
    ON a.user_id = u.user_id
WHERE a.user_id IS NOT NULL
  AND u.user_id IS NULL;

-- check: orphan_application_jobs | error | Applications must reference an existing job
SELECT
    CAST(a.application_id AS TEXT) AS violation_key,
    'job_id=' || CAST(a.job_id AS TEXT) || ' missing from jobs' AS detail
FROM applications a
LEFT JOIN jobs j
    ON a.job_id = j.job_id
WHERE a.job_id IS NOT NULL
  AND j.job_id IS NULL;

-- check: orphan_event_users | error | Events with user_id must reference an existing user
SELECT
    CAST(e.event_id AS TEXT) AS violation_key,
    'user_id=' || CAST(e.user_id AS TEXT) || ' missing from users' AS detail
FROM events e
LEFT JOIN users u
    ON e.user_id = u.user_id
WHERE e.user_id IS NOT NULL
  AND u.user_id IS NULL;

-- check: orphan_event_jobs | error | Events with job_id must reference an existing job
SELECT
    CAST(e.event_id AS TEXT) AS violation_key,
    'job_id=' || CAST(e.job_id AS TEXT) || ' missing from jobs' AS detail
FROM events e
LEFT JOIN jobs j
    ON e.job_id = j.job_id
WHERE e.job_id IS NOT NULL
  AND j.job_id IS NULL;

-- check: orphan_subscription_users | error | Subscriptions must reference an existing user
SELECT
    CAST(s.subscription_id AS TEXT) AS violation_key,
    'user_id=' || CAST(s.user_id AS TEXT) || ' missing from users' AS detail
FROM subscriptions s
LEFT JOIN users u
    ON s.user_id = u.user_id
WHERE s.user_id IS NOT NULL
  AND u.user_id IS NULL;

-- check: duplicate_user_emails | error | Normalized user emails must be unique
SELECT
    LOWER(TRIM(email)) AS violation_key,
    'duplicate_count=' || CAST(COUNT(*) AS TEXT) AS detail
FROM users
WHERE email IS NOT NULL
  AND TRIM(email) <> ''
GROUP BY LOWER(TRIM(email))
HAVING COUNT(*) > 1;

-- check: duplicate_applications | error | Each (user_id, job_id) application pair must appear at most once
SELECT
    CAST(user_id AS TEXT) || ':' || CAST(job_id AS TEXT) AS violation_key,
    'duplicate_count=' || CAST(COUNT(*) AS TEXT) AS detail
FROM applications
WHERE user_id IS NOT NULL
  AND job_id IS NOT NULL
GROUP BY user_id, job_id
HAVING COUNT(*) > 1;

-- check: duplicate_events | error | Identical (user_id, job_id, event_type, event_ts) events indicate un-deduplicated retries
SELECT
    CAST(user_id AS TEXT) || ':' || CAST(COALESCE(job_id, -1) AS TEXT) || ':' || event_type || ':' || event_ts AS violation_key,
    'duplicate_count=' || CAST(COUNT(*) AS TEXT) AS detail
FROM events
WHERE user_id IS NOT NULL
  AND event_type IS NOT NULL
  AND event_ts IS NOT NULL
GROUP BY user_id, COALESCE(job_id, -1), event_type, event_ts
HAVING COUNT(*) > 1;

-- check: missing_event_date_partitions | error | Event date spine between min and max event_ts must have no missing days
WITH RECURSIVE bounds AS (
    SELECT
        MIN(substr(event_ts, 1, 10)) AS min_date,
        MAX(substr(event_ts, 1, 10)) AS max_date
    FROM events
    WHERE event_ts IS NOT NULL
),
date_spine(metric_date) AS (
    SELECT min_date
    FROM bounds
    WHERE min_date IS NOT NULL
    UNION ALL
    SELECT date(metric_date, '+1 day')
    FROM date_spine, bounds
    WHERE metric_date < bounds.max_date
),
present_dates AS (
    SELECT DISTINCT substr(event_ts, 1, 10) AS metric_date
    FROM events
    WHERE event_ts IS NOT NULL
)
SELECT
    ds.metric_date AS violation_key,
    'missing event date partition' AS detail
FROM date_spine ds
LEFT JOIN present_dates pd
    ON ds.metric_date = pd.metric_date
WHERE pd.metric_date IS NULL
ORDER BY ds.metric_date;
