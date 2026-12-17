BEGIN;

DELETE FROM daily_funnel_summary;

WITH deduped_events AS (
    SELECT
        event_id,
        user_id,
        job_id,
        session_id,
        event_type,
        source_channel,
        event_ts
    FROM (
        SELECT
            e.event_id,
            e.user_id,
            e.job_id,
            e.session_id,
            e.event_type,
            e.source_channel,
            e.event_ts,
            ROW_NUMBER() OVER (
                PARTITION BY e.user_id, COALESCE(e.job_id, -1), e.event_type, e.event_ts
                ORDER BY e.event_id ASC
            ) AS rn
        FROM events e
        INNER JOIN users u
            ON e.user_id = u.user_id
        LEFT JOIN jobs j
            ON e.job_id = j.job_id
        WHERE e.user_id IS NOT NULL
          AND e.event_type IS NOT NULL
          AND e.event_ts IS NOT NULL
          AND (e.job_id IS NULL OR j.job_id IS NOT NULL)
    ) ranked_events
    WHERE rn = 1
),
deduped_applications AS (
    SELECT
        application_id,
        user_id,
        job_id,
        stage,
        applied_at,
        updated_at
    FROM (
        SELECT
            a.application_id,
            a.user_id,
            a.job_id,
            a.stage,
            a.applied_at,
            a.updated_at,
            ROW_NUMBER() OVER (
                PARTITION BY a.user_id, a.job_id
                ORDER BY a.updated_at DESC, a.application_id DESC
            ) AS rn
        FROM applications a
        INNER JOIN users u
            ON a.user_id = u.user_id
        INNER JOIN jobs j
            ON a.job_id = j.job_id
        WHERE a.user_id IS NOT NULL
          AND a.job_id IS NOT NULL
          AND a.applied_at IS NOT NULL
    ) ranked_apps
    WHERE rn = 1
),
all_metric_dates AS (
    SELECT substr(event_ts, 1, 10) AS metric_date
    FROM deduped_events
    UNION
    SELECT substr(applied_at, 1, 10) AS metric_date
    FROM deduped_applications
),
daily_events AS (
    SELECT
        substr(event_ts, 1, 10) AS metric_date,
        COUNT(DISTINCT CASE WHEN event_type = 'job_view' THEN user_id END) AS unique_job_viewers,
        SUM(CASE WHEN event_type = 'job_view' THEN 1 ELSE 0 END) AS total_job_views
    FROM deduped_events
    GROUP BY substr(event_ts, 1, 10)
),
daily_applications AS (
    SELECT
        substr(applied_at, 1, 10) AS metric_date,
        COUNT(DISTINCT user_id) AS unique_applicants,
        COUNT(*) AS total_applications,
        SUM(CASE WHEN stage = 'hired' THEN 1 ELSE 0 END) AS hired_applications
    FROM deduped_applications
    GROUP BY substr(applied_at, 1, 10)
),
daily_joined AS (
    SELECT
        d.metric_date,
        COALESCE(de.unique_job_viewers, 0) AS unique_job_viewers,
        COALESCE(de.total_job_views, 0) AS total_job_views,
        COALESCE(da.unique_applicants, 0) AS unique_applicants,
        COALESCE(da.total_applications, 0) AS total_applications,
        COALESCE(da.hired_applications, 0) AS hired_applications
    FROM all_metric_dates d
    LEFT JOIN daily_events de
        ON d.metric_date = de.metric_date
    LEFT JOIN daily_applications da
        ON d.metric_date = da.metric_date
)
INSERT INTO daily_funnel_summary (
    metric_date,
    unique_job_viewers,
    total_job_views,
    unique_applicants,
    total_applications,
    hired_applications,
    view_to_apply_rate,
    hire_rate,
    applications_dod_delta,
    rolling_7d_applications,
    cumulative_applications,
    refreshed_at
)
SELECT
    metric_date,
    unique_job_viewers,
    total_job_views,
    unique_applicants,
    total_applications,
    hired_applications,
    ROUND(COALESCE(CAST(unique_applicants AS REAL) / NULLIF(unique_job_viewers, 0), 0.0), 4) AS view_to_apply_rate,
    ROUND(COALESCE(CAST(hired_applications AS REAL) / NULLIF(total_applications, 0), 0.0), 4) AS hire_rate,
    total_applications - LAG(total_applications) OVER (ORDER BY metric_date) AS applications_dod_delta,
    SUM(total_applications) OVER (
        ORDER BY metric_date
        ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
    ) AS rolling_7d_applications,
    SUM(total_applications) OVER (
        ORDER BY metric_date
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS cumulative_applications,
    CURRENT_TIMESTAMP AS refreshed_at
FROM daily_joined
ORDER BY metric_date;

DELETE FROM monthly_cohort_summary;

WITH valid_users AS (
    SELECT
        user_id,
        substr(signup_date, 1, 7) AS cohort_month
    FROM users
    WHERE email IS NOT NULL
      AND signup_date IS NOT NULL
),
cohort_sizes AS (
    SELECT
        cohort_month,
        COUNT(*) AS cohort_size
    FROM valid_users
    GROUP BY cohort_month
),
deduped_events AS (
    SELECT
        user_id,
        substr(event_ts, 1, 7) AS activity_month
    FROM (
        SELECT
            e.user_id,
            e.event_ts,
            ROW_NUMBER() OVER (
                PARTITION BY e.user_id, COALESCE(e.job_id, -1), e.event_type, e.event_ts
                ORDER BY e.event_id ASC
            ) AS rn
        FROM events e
        INNER JOIN valid_users vu
            ON e.user_id = vu.user_id
        LEFT JOIN jobs j
            ON e.job_id = j.job_id
        WHERE e.event_type IS NOT NULL
          AND e.event_ts IS NOT NULL
          AND (e.job_id IS NULL OR j.job_id IS NOT NULL)
    ) ranked_events
    WHERE rn = 1
),
deduped_applications AS (
    SELECT
        user_id,
        stage,
        substr(applied_at, 1, 7) AS activity_month
    FROM (
        SELECT
            a.user_id,
            a.stage,
            a.applied_at,
            ROW_NUMBER() OVER (
                PARTITION BY a.user_id, a.job_id
                ORDER BY a.updated_at DESC, a.application_id DESC
            ) AS rn
        FROM applications a
        INNER JOIN valid_users vu
            ON a.user_id = vu.user_id
        INNER JOIN jobs j
            ON a.job_id = j.job_id
        WHERE a.applied_at IS NOT NULL
    ) ranked_apps
    WHERE rn = 1
),
observed_months AS (
    SELECT cohort_month AS activity_month FROM valid_users
    UNION
    SELECT activity_month FROM deduped_events
    UNION
    SELECT activity_month FROM deduped_applications
    UNION
    SELECT substr(started_at, 1, 7) AS activity_month FROM subscriptions
),
cohort_month_spine AS (
    SELECT
        cs.cohort_month,
        om.activity_month,
        cs.cohort_size,
        (CAST(substr(om.activity_month, 1, 4) AS INTEGER) - CAST(substr(cs.cohort_month, 1, 4) AS INTEGER)) * 12
        + (CAST(substr(om.activity_month, 6, 2) AS INTEGER) - CAST(substr(cs.cohort_month, 6, 2) AS INTEGER)) AS months_since_signup
    FROM cohort_sizes cs
    INNER JOIN observed_months om
        ON om.activity_month >= cs.cohort_month
),
user_monthly_engagement AS (
    SELECT DISTINCT
        vu.cohort_month,
        de.activity_month,
        de.user_id
    FROM deduped_events de
    INNER JOIN valid_users vu
        ON de.user_id = vu.user_id
    UNION
    SELECT DISTINCT
        vu.cohort_month,
        da.activity_month,
        da.user_id
    FROM deduped_applications da
    INNER JOIN valid_users vu
        ON da.user_id = vu.user_id
),
cohort_active_users AS (
    SELECT
        cohort_month,
        activity_month,
        COUNT(DISTINCT user_id) AS active_users
    FROM user_monthly_engagement
    GROUP BY cohort_month, activity_month
),
cohort_application_stats AS (
    SELECT
        vu.cohort_month,
        da.activity_month,
        COUNT(DISTINCT da.user_id) AS retained_applicants,
        COUNT(*) AS cohort_applications,
        SUM(CASE WHEN da.stage = 'hired' THEN 1 ELSE 0 END) AS cohort_hires
    FROM deduped_applications da
    INNER JOIN valid_users vu
        ON da.user_id = vu.user_id
    GROUP BY vu.cohort_month, da.activity_month
),
cohort_subscription_stats AS (
    SELECT
        cms.cohort_month,
        cms.activity_month,
        COUNT(DISTINCT s.user_id) AS active_paid_users,
        ROUND(COALESCE(SUM(s.monthly_amount_usd), 0.0), 2) AS cohort_mrr_usd
    FROM cohort_month_spine cms
    INNER JOIN valid_users vu
        ON vu.cohort_month = cms.cohort_month
    INNER JOIN subscriptions s
        ON s.user_id = vu.user_id
       AND substr(s.started_at, 1, 7) <= cms.activity_month
       AND (
           (s.status = 'active' AND (s.ended_at IS NULL OR substr(s.ended_at, 1, 7) >= cms.activity_month))
           OR (s.status = 'canceled' AND s.ended_at IS NOT NULL AND substr(s.ended_at, 1, 7) > cms.activity_month)
       )
    GROUP BY cms.cohort_month, cms.activity_month
),
cohort_joined AS (
    SELECT
        cms.cohort_month,
        cms.activity_month,
        cms.months_since_signup,
        cms.cohort_size,
        COALESCE(cau.active_users, 0) AS active_users,
        COALESCE(cas.retained_applicants, 0) AS retained_applicants,
        COALESCE(cas.cohort_applications, 0) AS cohort_applications,
        COALESCE(cas.cohort_hires, 0) AS cohort_hires,
        COALESCE(css.active_paid_users, 0) AS active_paid_users,
        COALESCE(css.cohort_mrr_usd, 0.0) AS cohort_mrr_usd
    FROM cohort_month_spine cms
    LEFT JOIN cohort_active_users cau
        ON cms.cohort_month = cau.cohort_month
       AND cms.activity_month = cau.activity_month
    LEFT JOIN cohort_application_stats cas
        ON cms.cohort_month = cas.cohort_month
       AND cms.activity_month = cas.activity_month
    LEFT JOIN cohort_subscription_stats css
        ON cms.cohort_month = css.cohort_month
       AND cms.activity_month = css.activity_month
)
INSERT INTO monthly_cohort_summary (
    cohort_month,
    activity_month,
    months_since_signup,
    cohort_size,
    active_users,
    retained_applicants,
    cohort_applications,
    cohort_hires,
    active_paid_users,
    cohort_mrr_usd,
    retention_rate,
    cumulative_cohort_applications,
    mrr_mom_delta_usd,
    refreshed_at
)
SELECT
    cohort_month,
    activity_month,
    months_since_signup,
    cohort_size,
    active_users,
    retained_applicants,
    cohort_applications,
    cohort_hires,
    active_paid_users,
    cohort_mrr_usd,
    ROUND(COALESCE(CAST(active_users AS REAL) / NULLIF(cohort_size, 0), 0.0), 4) AS retention_rate,
    SUM(cohort_applications) OVER (
        PARTITION BY cohort_month
        ORDER BY activity_month
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS cumulative_cohort_applications,
    ROUND(
        cohort_mrr_usd - LAG(cohort_mrr_usd) OVER (
            PARTITION BY cohort_month
            ORDER BY activity_month
        ),
        2
    ) AS mrr_mom_delta_usd,
    CURRENT_TIMESTAMP AS refreshed_at
FROM cohort_joined
ORDER BY cohort_month, activity_month;

COMMIT;
