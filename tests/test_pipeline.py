from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest

from src.checks import ValidationError, run_checks
from src.pipeline import (
    clean_dirty_rows,
    connect_db,
    init_db,
    main as cli_main,
    refresh_summaries,
    seed_sample_data,
)


@pytest.fixture()
def db() -> sqlite3.Connection:
    conn = connect_db(Path(":memory:"), enforce_foreign_keys=False)
    init_db(conn)
    yield conn
    conn.close()


def _insert_minimal_baseline(conn: sqlite3.Connection) -> None:
    conn.executemany(
        "INSERT INTO users VALUES (?, ?, ?, ?, ?, ?);",
        [
            (1, "emp@acme.io", "employer", "US", "direct", "2026-10-01"),
            (2, "alice@example.com", "candidate", "US", "organic", "2026-10-05"),
            (3, "bob@example.com", "candidate", "DE", "referral", "2026-11-02"),
        ],
    )
    conn.executemany(
        "INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);",
        [
            (10, 1, "Data Engineer", "Data", "remote", 130000, 160000, "open", "2026-10-02T09:00:00Z"),
            (11, 1, "Analytics Engineer", "Data", "hybrid", 120000, 150000, "open", "2026-10-03T09:00:00Z"),
        ],
    )
    conn.commit()


def test_schema_creates_expected_tables(db: sqlite3.Connection) -> None:
    rows = db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name;"
    ).fetchall()
    tables = {r["name"] for r in rows}
    assert {
        "users",
        "jobs",
        "applications",
        "events",
        "subscriptions",
        "daily_funnel_summary",
        "monthly_cohort_summary",
    }.issubset(tables)


def test_summary_joins_exclude_orphans_and_nulls(db: sqlite3.Connection) -> None:
    _insert_minimal_baseline(db)
    db.executemany(
        "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?);",
        [
            (1, 2, 10, "s1", "job_view", "organic", "2026-11-05T10:00:00Z"),
            (2, None, 10, "s2", "job_view", "organic", "2026-11-05T10:05:00Z"),
            (3, 999, 10, "s3", "job_view", "organic", "2026-11-05T10:10:00Z"),
            (4, 2, 999, "s4", "job_view", "organic", "2026-11-05T10:15:00Z"),
        ],
    )
    db.executemany(
        "INSERT INTO applications VALUES (?, ?, ?, ?, ?, ?);",
        [
            (1, 2, 10, "hired", "2026-11-05T11:00:00Z", "2026-11-06T11:00:00Z"),
            (2, 999, 10, "submitted", "2026-11-05T11:05:00Z", "2026-11-05T11:05:00Z"),
            (3, 2, 999, "submitted", "2026-11-05T11:10:00Z", "2026-11-05T11:10:00Z"),
        ],
    )
    db.commit()

    refresh_summaries(db, skip_checks=True)
    row = db.execute(
        "SELECT * FROM daily_funnel_summary WHERE metric_date = '2026-11-05';"
    ).fetchone()
    assert row is not None
    assert row["unique_job_viewers"] == 1
    assert row["total_job_views"] == 1
    assert row["unique_applicants"] == 1
    assert row["total_applications"] == 1
    assert row["hired_applications"] == 1


def test_row_number_deduplication_in_summary_sql(db: sqlite3.Connection) -> None:
    _insert_minimal_baseline(db)
    db.executemany(
        "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?);",
        [
            (1, 2, 10, "s1", "job_view", "organic", "2026-11-10T09:00:00Z"),
            (2, 2, 10, "s1", "job_view", "organic", "2026-11-10T09:00:00Z"),
            (3, 3, 10, "s2", "job_view", "referral", "2026-11-10T09:30:00Z"),
        ],
    )
    db.executemany(
        "INSERT INTO applications VALUES (?, ?, ?, ?, ?, ?);",
        [
            (1, 2, 10, "submitted", "2026-11-10T10:00:00Z", "2026-11-10T10:00:00Z"),
            (2, 2, 10, "hired", "2026-11-10T10:00:00Z", "2026-11-12T15:00:00Z"),
        ],
    )
    db.commit()

    refresh_summaries(db, skip_checks=True)
    row = db.execute(
        "SELECT * FROM daily_funnel_summary WHERE metric_date = '2026-11-10';"
    ).fetchone()
    assert row["unique_job_viewers"] == 2
    assert row["total_job_views"] == 2
    assert row["total_applications"] == 1
    assert row["hired_applications"] == 1
    assert row["view_to_apply_rate"] == pytest.approx(0.5)
    assert row["hire_rate"] == pytest.approx(1.0)


def test_daily_funnel_lag_and_rolling_window_math(db: sqlite3.Connection) -> None:
    users = [(1, "emp@acme.io", "employer", "US", "direct", "2026-11-01")]
    for uid in range(2, 12):
        users.append((uid, f"u{uid}@example.com", "candidate", "US", "organic", "2026-11-01"))
    db.executemany("INSERT INTO users VALUES (?, ?, ?, ?, ?, ?);", users)

    jobs = [
        (100 + idx, 1, f"Role {idx}", "Data", "remote", 100000, 120000, "open", "2026-11-01T08:00:00Z")
        for idx in range(10)
    ]
    db.executemany("INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);", jobs)

    daily_counts = [1, 3, 0, 2, 4, 1, 2, 5, 1]
    start = date(2026, 12, 1)
    app_id = 1
    event_id = 1
    for offset, count in enumerate(daily_counts):
        day_str = (start + timedelta(days=offset)).isoformat()
        db.execute(
            "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?);",
            (event_id, 2, 100, f"s-{offset}", "job_view", "organic", f"{day_str}T09:00:00Z"),
        )
        event_id += 1
        for i in range(count):
            uid = 2 + i
            jid = 100 + offset
            stage = "hired" if i == 0 and offset % 2 == 0 else "submitted"
            db.execute(
                "INSERT INTO applications VALUES (?, ?, ?, ?, ?, ?);",
                (app_id, uid, jid, stage, f"{day_str}T12:00:00Z", f"{day_str}T12:00:00Z"),
            )
            app_id += 1
    db.commit()

    refresh_summaries(db, skip_checks=True)
    rows = db.execute(
        "SELECT * FROM daily_funnel_summary ORDER BY metric_date ASC;"
    ).fetchall()
    assert len(rows) == 9

    assert rows[0]["applications_dod_delta"] is None
    assert [r["applications_dod_delta"] for r in rows[1:]] == [2, -3, 2, 2, -3, 1, 3, -4]
    assert [r["rolling_7d_applications"] for r in rows] == [1, 4, 4, 6, 10, 11, 13, 17, 15]
    assert [r["cumulative_applications"] for r in rows] == [1, 4, 4, 6, 10, 11, 13, 18, 19]


def test_monthly_cohort_window_math_prevents_fanout(db: sqlite3.Connection) -> None:
    _insert_minimal_baseline(db)
    db.execute(
        "INSERT INTO jobs VALUES (12, 1, 'Platform Engineer', 'Engineering', 'remote', 140000, 170000, 'open', '2026-10-04T09:00:00Z');"
    )
    db.executemany(
        "INSERT INTO subscriptions VALUES (?, ?, ?, ?, ?, ?, ?);",
        [
            (1, 2, "growth", 100.0, "active", "2026-10-05", None),
            (2, 3, "starter", 40.0, "canceled", "2026-11-02", "2026-12-03"),
        ],
    )
    # Paid user 2 submits two applications in 2026-10; MRR must remain 100.00 (no fan-out)
    db.executemany(
        "INSERT INTO applications VALUES (?, ?, ?, ?, ?, ?);",
        [
            (1, 2, 10, "hired", "2026-10-06T10:00:00Z", "2026-10-20T10:00:00Z"),
            (2, 2, 11, "submitted", "2026-10-07T10:00:00Z", "2026-10-07T10:00:00Z"),
            (3, 2, 12, "submitted", "2026-11-04T10:00:00Z", "2026-11-04T10:00:00Z"),
            (4, 3, 10, "submitted", "2026-11-05T10:00:00Z", "2026-11-05T10:00:00Z"),
        ],
    )
    db.executemany(
        "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?);",
        [
            (1, 2, 10, "s1", "job_view", "organic", "2026-10-06T09:00:00Z"),
            (2, 2, 10, "s2", "job_view", "organic", "2026-12-01T09:00:00Z"),
        ],
    )
    db.commit()

    refresh_summaries(db, skip_checks=True)
    oct_rows = db.execute(
        """
        SELECT * FROM monthly_cohort_summary
        WHERE cohort_month = '2026-10'
        ORDER BY activity_month;
        """
    ).fetchall()
    assert len(oct_rows) == 3
    assert [r["months_since_signup"] for r in oct_rows] == [0, 1, 2]
    assert oct_rows[0]["cohort_mrr_usd"] == pytest.approx(100.0)
    assert oct_rows[0]["cohort_applications"] == 2
    assert oct_rows[0]["cumulative_cohort_applications"] == 2
    assert oct_rows[0]["mrr_mom_delta_usd"] is None
    assert oct_rows[1]["cumulative_cohort_applications"] == 3
    assert oct_rows[1]["mrr_mom_delta_usd"] == pytest.approx(0.0)
    assert oct_rows[2]["cumulative_cohort_applications"] == 3

    nov_rows = db.execute(
        """
        SELECT * FROM monthly_cohort_summary
        WHERE cohort_month = '2026-11'
        ORDER BY activity_month;
        """
    ).fetchall()
    assert nov_rows[0]["cohort_mrr_usd"] == pytest.approx(40.0)
    assert nov_rows[1]["cohort_mrr_usd"] == pytest.approx(0.0)
    assert nov_rows[1]["mrr_mom_delta_usd"] == pytest.approx(-40.0)


def test_summary_refresh_is_idempotent(db: sqlite3.Connection) -> None:
    seed_sample_data(db, include_dirty=False)
    refresh_summaries(db)
    first_daily = [
        tuple(r[:-1])
        for r in db.execute(
            "SELECT * FROM daily_funnel_summary ORDER BY metric_date;"
        ).fetchall()
    ]
    first_cohort = [
        tuple(r[:-1])
        for r in db.execute(
            "SELECT * FROM monthly_cohort_summary ORDER BY cohort_month, activity_month;"
        ).fetchall()
    ]

    refresh_summaries(db)
    second_daily = [
        tuple(r[:-1])
        for r in db.execute(
            "SELECT * FROM daily_funnel_summary ORDER BY metric_date;"
        ).fetchall()
    ]
    second_cohort = [
        tuple(r[:-1])
        for r in db.execute(
            "SELECT * FROM monthly_cohort_summary ORDER BY cohort_month, activity_month;"
        ).fetchall()
    ]

    assert first_daily == second_daily
    assert first_cohort == second_cohort


def test_checks_detect_nulls_orphans_and_duplicates(db: sqlite3.Connection) -> None:
    seed_sample_data(db, include_dirty=True)
    db.execute(
        "INSERT INTO users VALUES (99, NULL, 'candidate', 'US', 'organic', '2026-12-01');"
    )
    db.execute(
        "INSERT INTO users VALUES (100, 'MAYA.LIN@example.com', 'candidate', 'US', 'organic', '2026-12-02');"
    )
    db.commit()

    report = run_checks(db)
    assert not report.passed
    failed = {r.name: r.violation_count for r in report.failed_checks}
    assert failed["null_user_keys"] == 1
    assert failed["null_event_keys"] == 1
    assert failed["orphan_application_jobs"] == 1
    assert failed["duplicate_user_emails"] == 1
    assert failed["duplicate_applications"] == 1
    assert failed["duplicate_events"] == 1


def test_checks_detect_missing_date_partitions(db: sqlite3.Connection) -> None:
    seed_sample_data(db, include_dirty=False, drop_event_date="2026-12-07")
    report = run_checks(db)
    assert not report.passed
    missing = next(r for r in report.results if r.name == "missing_event_date_partitions")
    assert not missing.passed
    assert missing.violation_count == 1
    assert missing.samples[0][0] == "2026-12-07"


def test_validation_gate_blocks_refresh_on_dirty_data(db: sqlite3.Connection) -> None:
    seed_sample_data(db, include_dirty=True)
    with pytest.raises(ValidationError):
        refresh_summaries(db)

    daily_count = db.execute("SELECT COUNT(*) FROM daily_funnel_summary;").fetchone()[0]
    cohort_count = db.execute("SELECT COUNT(*) FROM monthly_cohort_summary;").fetchone()[0]
    assert daily_count == 0
    assert cohort_count == 0

    removed = clean_dirty_rows(db)
    assert removed["applications"] == 2
    assert removed["events"] == 2

    report = refresh_summaries(db)
    assert report.passed
    assert db.execute("SELECT COUNT(*) FROM daily_funnel_summary;").fetchone()[0] > 0


def test_cli_run_modes(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_test.sqlite"
    assert cli_main(["run", "--db", str(db_file)]) == 0
    assert cli_main(["check", "--db", str(db_file)]) == 0

    strict_db = tmp_path / "strict_test.sqlite"
    assert cli_main(["run", "--strict", "--db", str(strict_db)]) == 1
