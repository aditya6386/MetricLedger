CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    email TEXT,
    user_role TEXT NOT NULL CHECK (user_role IN ('candidate', 'employer')),
    country TEXT NOT NULL,
    acquisition_channel TEXT NOT NULL,
    signup_date DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    job_id INTEGER PRIMARY KEY,
    employer_id INTEGER NOT NULL REFERENCES users (user_id),
    title TEXT NOT NULL,
    department TEXT NOT NULL,
    location_type TEXT NOT NULL CHECK (location_type IN ('remote', 'hybrid', 'onsite')),
    salary_min INTEGER,
    salary_max INTEGER,
    status TEXT NOT NULL CHECK (status IN ('open', 'paused', 'closed')),
    posted_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS applications (
    application_id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users (user_id),
    job_id INTEGER REFERENCES jobs (job_id),
    stage TEXT NOT NULL CHECK (stage IN ('submitted', 'screening', 'interview', 'offer', 'hired', 'rejected')),
    applied_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    event_id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users (user_id),
    job_id INTEGER REFERENCES jobs (job_id),
    session_id TEXT,
    event_type TEXT CHECK (event_type IN ('page_view', 'job_view', 'apply_start', 'apply_submit')),
    source_channel TEXT NOT NULL,
    event_ts TIMESTAMP
);

CREATE TABLE IF NOT EXISTS subscriptions (
    subscription_id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users (user_id),
    plan_tier TEXT NOT NULL CHECK (plan_tier IN ('starter', 'growth', 'enterprise')),
    monthly_amount_usd NUMERIC(10, 2) NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('active', 'canceled', 'past_due')),
    started_at DATE NOT NULL,
    ended_at DATE
);

CREATE TABLE IF NOT EXISTS daily_funnel_summary (
    metric_date DATE PRIMARY KEY,
    unique_job_viewers INTEGER NOT NULL,
    total_job_views INTEGER NOT NULL,
    unique_applicants INTEGER NOT NULL,
    total_applications INTEGER NOT NULL,
    hired_applications INTEGER NOT NULL,
    view_to_apply_rate NUMERIC(6, 4) NOT NULL,
    hire_rate NUMERIC(6, 4) NOT NULL,
    applications_dod_delta INTEGER,
    rolling_7d_applications INTEGER NOT NULL,
    cumulative_applications INTEGER NOT NULL,
    refreshed_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS monthly_cohort_summary (
    cohort_month TEXT NOT NULL,
    activity_month TEXT NOT NULL,
    months_since_signup INTEGER NOT NULL,
    cohort_size INTEGER NOT NULL,
    active_users INTEGER NOT NULL,
    retained_applicants INTEGER NOT NULL,
    cohort_applications INTEGER NOT NULL,
    cohort_hires INTEGER NOT NULL,
    active_paid_users INTEGER NOT NULL,
    cohort_mrr_usd NUMERIC(12, 2) NOT NULL,
    retention_rate NUMERIC(6, 4) NOT NULL,
    cumulative_cohort_applications INTEGER NOT NULL,
    mrr_mom_delta_usd NUMERIC(12, 2),
    refreshed_at TIMESTAMP NOT NULL,
    PRIMARY KEY (cohort_month, activity_month)
);

CREATE INDEX IF NOT EXISTS idx_users_signup_date ON users (signup_date);
CREATE INDEX IF NOT EXISTS idx_jobs_employer_id ON jobs (employer_id);
CREATE INDEX IF NOT EXISTS idx_applications_user_job ON applications (user_id, job_id);
CREATE INDEX IF NOT EXISTS idx_applications_applied_at ON applications (applied_at);
CREATE INDEX IF NOT EXISTS idx_events_ts_type ON events (event_ts, event_type);
CREATE INDEX IF NOT EXISTS idx_events_user_job ON events (user_id, job_id);
CREATE INDEX IF NOT EXISTS idx_subscriptions_user_status ON subscriptions (user_id, status);
CREATE INDEX IF NOT EXISTS idx_monthly_cohort_activity ON monthly_cohort_summary (activity_month);
