from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from src.checks import (
    DEFAULT_CHECKS_PATH,
    ValidationError,
    ValidationReport,
    format_report,
    run_checks,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SCHEMA_PATH = PROJECT_ROOT / "sql" / "schema.sql"
DEFAULT_SUMMARY_SQL_PATH = PROJECT_ROOT / "sql" / "summary_tables.sql"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "metric_ledger.sqlite"


def connect_db(db_path: Path, enforce_foreign_keys: bool = True) -> sqlite3.Connection:
    """Open a SQLite connection with row access and optional FK enforcement."""
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    pragma = "ON" if enforce_foreign_keys else "OFF"
    conn.execute(f"PRAGMA foreign_keys = {pragma};")
    return conn


def init_db(conn: sqlite3.Connection, schema_path: Path = DEFAULT_SCHEMA_PATH) -> None:
    """Create raw OLTP and reporting summary tables from schema.sql."""
    schema_sql = schema_path.read_text(encoding="utf-8")
    conn.executescript(schema_sql)


def _clear_all_tables(conn: sqlite3.Connection) -> None:
    """Reset all tables so seeding is repeatable on an existing database."""
    conn.execute("PRAGMA foreign_keys = OFF;")
    for table in (
        "daily_funnel_summary",
        "monthly_cohort_summary",
        "events",
        "applications",
        "subscriptions",
        "jobs",
        "users",
    ):
        conn.execute(f"DELETE FROM {table};")
    conn.commit()


def seed_sample_data(
    conn: sqlite3.Connection,
    include_dirty: bool = False,
    drop_event_date: Optional[str] = None,
) -> dict[str, int]:
    """Populate realistic job-board and SaaS analytics data."""
    _clear_all_tables(conn)

    users = [
        (1, "talent@acme-ai.io", "employer", "US", "direct", "2026-10-18"),
        (2, "hiring@nordicdata.se", "employer", "SE", "referral", "2026-10-20"),
        (3, "jobs@vervecloud.de", "employer", "DE", "paid_search", "2026-11-02"),
        (4, "people@kestrel.uk", "employer", "UK", "organic", "2026-11-08"),
        (5, "maya.lin@example.com", "candidate", "US", "organic", "2026-10-25"),
        (6, "liam.ortega@example.com", "candidate", "US", "paid_search", "2026-10-26"),
        (7, "priya.nair@example.com", "candidate", "IN", "referral", "2026-10-27"),
        (8, "noah.klein@example.com", "candidate", "DE", "organic", "2026-10-28"),
        (9, "sofia.rossi@example.com", "candidate", "IT", "social", "2026-10-29"),
        (10, "ethan.brooks@example.com", "candidate", "CA", "direct", "2026-10-30"),
        (11, "ava.chen@example.com", "candidate", "US", "organic", "2026-11-03"),
        (12, "lucas.silva@example.com", "candidate", "BR", "social", "2026-11-06"),
        (13, "chloe.dubois@example.com", "candidate", "FR", "referral", "2026-11-11"),
        (14, "omar.farooq@example.com", "candidate", "AE", "paid_search", "2026-11-15"),
        (15, "hana.sato@example.com", "candidate", "JP", "organic", "2026-11-19"),
        (16, "david.kim@example.com", "candidate", "US", "direct", "2026-12-01"),
        (17, "elena.popov@example.com", "candidate", "NL", "organic", "2026-12-03"),
        (18, "mateo.vega@example.com", "candidate", "ES", "paid_search", "2026-12-05"),
        (19, "zoe.martin@example.com", "candidate", "UK", "referral", "2026-12-07"),
        (20, "arjun.mehta@example.com", "candidate", "IN", "organic", "2026-12-09"),
    ]

    jobs = [
        (101, 1, "Data Engineer", "Data", "remote", 135000, 165000, "open", "2026-10-24T09:00:00Z"),
        (102, 1, "Analytics Engineer", "Data", "hybrid", 125000, 150000, "open", "2026-10-25T10:00:00Z"),
        (103, 2, "Backend Platform Engineer", "Engineering", "remote", 140000, 175000, "open", "2026-10-26T11:00:00Z"),
        (104, 2, "Senior Product Analyst", "Product", "hybrid", 115000, 140000, "open", "2026-11-01T08:30:00Z"),
        (105, 3, "ML Infrastructure Engineer", "Engineering", "onsite", 150000, 185000, "open", "2026-11-04T09:15:00Z"),
        (106, 3, "Product Designer", "Design", "remote", 110000, 135000, "paused", "2026-11-10T14:00:00Z"),
        (107, 4, "Staff Data Architect", "Data", "hybrid", 170000, 210000, "open", "2026-11-12T10:45:00Z"),
        (108, 4, "Growth Marketing Analyst", "Product", "remote", 95000, 120000, "closed", "2026-11-18T16:00:00Z"),
    ]

    subscriptions = [
        (201, 1, "enterprise", 499.00, "active", "2026-10-20", None),
        (202, 2, "growth", 149.00, "active", "2026-10-22", None),
        (203, 5, "starter", 29.00, "canceled", "2026-10-26", "2026-12-04"),
        (204, 3, "growth", 149.00, "active", "2026-11-03", None),
        (205, 4, "enterprise", 499.00, "active", "2026-11-09", None),
        (206, 11, "starter", 29.00, "active", "2026-11-15", None),
        (207, 16, "starter", 29.00, "active", "2026-12-02", None),
    ]

    applications = [
        (301, 5, 101, "hired", "2026-10-26T14:00:00Z", "2026-11-10T17:00:00Z"),
        (302, 6, 102, "interview", "2026-10-28T11:30:00Z", "2026-11-05T09:00:00Z"),
        (303, 7, 101, "rejected", "2026-10-30T15:20:00Z", "2026-11-08T12:00:00Z"),
        (304, 8, 103, "offer", "2026-11-02T10:00:00Z", "2026-11-18T16:30:00Z"),
        (305, 9, 104, "hired", "2026-11-05T13:45:00Z", "2026-11-22T11:00:00Z"),
        (306, 11, 105, "screening", "2026-11-08T09:15:00Z", "2026-11-12T10:00:00Z"),
        (307, 12, 106, "submitted", "2026-11-12T16:10:00Z", "2026-11-12T16:10:00Z"),
        (308, 13, 107, "hired", "2026-11-18T12:00:00Z", "2026-12-01T15:00:00Z"),
        (309, 5, 107, "interview", "2026-12-01T10:20:00Z", "2026-12-06T14:00:00Z"),
        (310, 6, 103, "submitted", "2026-12-02T11:05:00Z", "2026-12-02T11:05:00Z"),
        (311, 11, 101, "hired", "2026-12-03T09:40:00Z", "2026-12-11T16:00:00Z"),
        (312, 14, 105, "screening", "2026-12-04T15:10:00Z", "2026-12-07T09:30:00Z"),
        (313, 16, 101, "offer", "2026-12-05T13:00:00Z", "2026-12-12T10:45:00Z"),
        (314, 17, 102, "submitted", "2026-12-06T14:25:00Z", "2026-12-06T14:25:00Z"),
        (315, 18, 104, "rejected", "2026-12-08T10:50:00Z", "2026-12-10T11:15:00Z"),
        (316, 19, 107, "hired", "2026-12-09T16:05:00Z", "2026-12-14T15:30:00Z"),
        (317, 20, 101, "screening", "2026-12-10T11:45:00Z", "2026-12-13T09:00:00Z"),
        (318, 16, 103, "submitted", "2026-12-12T14:15:00Z", "2026-12-12T14:15:00Z"),
        (319, 17, 105, "interview", "2026-12-13T09:30:00Z", "2026-12-14T12:00:00Z"),
        (320, 18, 102, "submitted", "2026-12-14T13:20:00Z", "2026-12-14T13:20:00Z"),
    ]

    events: list[tuple[int, Optional[int], Optional[int], str, str, str, str]] = []
    channels = ("organic", "paid_search", "referral", "direct", "social")
    start_day = date(2026, 10, 25)
    end_day = date(2026, 12, 14)
    event_id = 1000

    current_day = start_day
    while current_day <= end_day:
        day_str = current_day.isoformat()
        if drop_event_date == day_str:
            current_day += timedelta(days=1)
            continue

        day_offset = (current_day - start_day).days
        # Deterministic daily traffic across active candidate cohorts
        eligible_candidates = [u[0] for u in users if u[2] == "candidate" and u[5] <= day_str]
        for idx in range(3):
            uid = eligible_candidates[(day_offset + idx * 2) % len(eligible_candidates)]
            jid = jobs[(day_offset + idx) % len(jobs)][0]
            channel = channels[(uid + idx) % len(channels)]
            event_id += 1
            events.append(
                (
                    event_id,
                    uid,
                    None,
                    f"sess-{day_str}-{uid}",
                    "page_view",
                    channel,
                    f"{day_str}T08:{10 + idx * 12:02d}:00Z",
                )
            )
            event_id += 1
            events.append(
                (
                    event_id,
                    uid,
                    jid,
                    f"sess-{day_str}-{uid}",
                    "job_view",
                    channel,
                    f"{day_str}T09:{15 + idx * 10:02d}:00Z",
                )
            )
        current_day += timedelta(days=1)

    for app_id, uid, jid, _stage, applied_at, _updated_at in applications:
        app_day = applied_at[:10]
        if drop_event_date == app_day:
            continue
        event_id += 1
        events.append(
            (
                event_id,
                uid,
                jid,
                f"sess-app-{app_id}",
                "job_view",
                "organic",
                f"{app_day}T09:55:00Z",
            )
        )
        event_id += 1
        events.append(
            (
                event_id,
                uid,
                jid,
                f"sess-app-{app_id}",
                "apply_submit",
                "organic",
                applied_at,
            )
        )

    if include_dirty:
        # Intentional dirty edge cases: null key, orphan FK, duplicate application, duplicate retry event
        events.append((9001, None, 101, "sess-dirty-null", "job_view", "organic", "2026-12-10T10:15:00Z"))
        first_event = events[0]
        events.append((9002, first_event[1], first_event[2], first_event[3], first_event[4], first_event[5], first_event[6]))
        applications.append((9001, 5, 99999, "submitted", "2026-12-10T11:00:00Z", "2026-12-10T11:00:00Z"))
        applications.append((9002, 6, 102, "interview", "2026-10-28T11:30:00Z", "2026-11-06T09:00:00Z"))

    conn.execute("PRAGMA foreign_keys = OFF;")
    conn.executemany("INSERT INTO users VALUES (?, ?, ?, ?, ?, ?);", users)
    conn.executemany("INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);", jobs)
    conn.executemany("INSERT INTO subscriptions VALUES (?, ?, ?, ?, ?, ?, ?);", subscriptions)
    conn.executemany("INSERT INTO applications VALUES (?, ?, ?, ?, ?, ?);", applications)
    conn.executemany("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?);", events)
    conn.commit()

    return {
        "users": len(users),
        "jobs": len(jobs),
        "subscriptions": len(subscriptions),
        "applications": len(applications),
        "events": len(events),
    }


def clean_dirty_rows(conn: sqlite3.Connection) -> dict[str, int]:
    """Filter null keys, orphan FKs, and natural-key duplicates from raw tables."""
    removed: dict[str, int] = {}

    with conn:
        cur = conn.execute(
            """
            DELETE FROM users
            WHERE email IS NULL
               OR TRIM(email) = ''
               OR signup_date IS NULL
               OR user_id NOT IN (
                   SELECT MIN(user_id)
                   FROM users
                   WHERE email IS NOT NULL AND TRIM(email) <> ''
                   GROUP BY LOWER(TRIM(email))
               );
            """
        )
        removed["users"] = cur.rowcount

        cur = conn.execute(
            """
            DELETE FROM jobs
            WHERE employer_id NOT IN (SELECT user_id FROM users);
            """
        )
        removed["jobs"] = cur.rowcount

        cur = conn.execute(
            """
            DELETE FROM subscriptions
            WHERE user_id IS NULL
               OR started_at IS NULL
               OR user_id NOT IN (SELECT user_id FROM users);
            """
        )
        removed["subscriptions"] = cur.rowcount

        cur = conn.execute(
            """
            DELETE FROM applications
            WHERE user_id IS NULL
               OR job_id IS NULL
               OR applied_at IS NULL
               OR user_id NOT IN (SELECT user_id FROM users)
               OR job_id NOT IN (SELECT job_id FROM jobs)
               OR application_id NOT IN (
                   SELECT application_id
                   FROM (
                       SELECT
                           application_id,
                           ROW_NUMBER() OVER (
                               PARTITION BY user_id, job_id
                               ORDER BY updated_at DESC, application_id DESC
                           ) AS rn
                       FROM applications
                       WHERE user_id IS NOT NULL AND job_id IS NOT NULL
                   ) ranked
                   WHERE rn = 1
               );
            """
        )
        removed["applications"] = cur.rowcount

        cur = conn.execute(
            """
            DELETE FROM events
            WHERE user_id IS NULL
               OR event_type IS NULL
               OR event_ts IS NULL
               OR user_id NOT IN (SELECT user_id FROM users)
               OR (job_id IS NOT NULL AND job_id NOT IN (SELECT job_id FROM jobs))
               OR event_id NOT IN (
                   SELECT event_id
                   FROM (
                       SELECT
                           event_id,
                           ROW_NUMBER() OVER (
                               PARTITION BY user_id, COALESCE(job_id, -1), event_type, event_ts
                               ORDER BY event_id ASC
                           ) AS rn
                       FROM events
                       WHERE user_id IS NOT NULL
                         AND event_type IS NOT NULL
                         AND event_ts IS NOT NULL
                   ) ranked
                   WHERE rn = 1
               );
            """
        )
        removed["events"] = cur.rowcount

    return removed


def refresh_summaries(
    conn: sqlite3.Connection,
    checks_path: Path = DEFAULT_CHECKS_PATH,
    summary_sql_path: Path = DEFAULT_SUMMARY_SQL_PATH,
    skip_checks: bool = False,
) -> ValidationReport:
    """Validate raw integrity checks and refresh summary tables idempotently."""
    report = run_checks(conn, checks_path=checks_path)
    if not skip_checks and not report.passed:
        raise ValidationError(report)

    summary_sql = summary_sql_path.read_text(encoding="utf-8")
    conn.executescript(summary_sql)
    return report


def format_summary_preview(conn: sqlite3.Connection, limit: int = 7) -> str:
    """Render recent rows from both summary tables for CLI inspection."""
    daily_rows = conn.execute(
        """
        SELECT
            metric_date,
            unique_job_viewers,
            total_applications,
            hired_applications,
            view_to_apply_rate,
            applications_dod_delta,
            rolling_7d_applications,
            cumulative_applications
        FROM daily_funnel_summary
        ORDER BY metric_date DESC
        LIMIT ?;
        """,
        (limit,),
    ).fetchall()

    cohort_rows = conn.execute(
        """
        SELECT
            cohort_month,
            activity_month,
            months_since_signup,
            cohort_size,
            active_users,
            cohort_applications,
            cohort_mrr_usd,
            retention_rate,
            mrr_mom_delta_usd
        FROM monthly_cohort_summary
        ORDER BY cohort_month, activity_month;
        """
    ).fetchall()

    lines = ["", "Daily Funnel Summary (latest rows):"]
    lines.append(
        "  date       | viewers | apps | hires | conv_rate | dod_delta | roll_7d | cum_apps"
    )
    for row in reversed(daily_rows):
        dod = "   -" if row["applications_dod_delta"] is None else f"{row['applications_dod_delta']:+4d}"
        lines.append(
            f"  {row['metric_date']} | {row['unique_job_viewers']:7d} | {row['total_applications']:4d} | "
            f"{row['hired_applications']:5d} | {row['view_to_apply_rate']:9.4f} | {dod:>9} | "
            f"{row['rolling_7d_applications']:7d} | {row['cumulative_applications']:8d}"
        )

    lines.append("")
    lines.append("Monthly Cohort Summary:")
    lines.append(
        "  cohort  | activity | month_n | size | active | apps | mrr_usd | retention | mrr_delta"
    )
    for row in cohort_rows:
        mrr_delta = "     -" if row["mrr_mom_delta_usd"] is None else f"{row['mrr_mom_delta_usd']:+9.2f}"
        lines.append(
            f"  {row['cohort_month']} | {row['activity_month']}  | {row['months_since_signup']:7d} | "
            f"{row['cohort_size']:4d} | {row['active_users']:6d} | {row['cohort_applications']:4d} | "
            f"{row['cohort_mrr_usd']:7.2f} | {row['retention_rate']:9.4f} | {mrr_delta:>9}"
        )

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="metricledger",
        description="MetricLedger OLTP seeding, integrity gating, and summary refresh CLI.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    for name in ("init", "seed", "check", "clean", "refresh", "run", "show"):
        sub = subparsers.add_parser(name)
        sub.add_argument(
            "--db",
            type=Path,
            default=DEFAULT_DB_PATH,
            help=f"Path to SQLite database (default: {DEFAULT_DB_PATH})",
        )
        if name == "seed":
            sub.add_argument(
                "--include-dirty",
                action="store_true",
                help="Insert intentional null-key, orphan-FK, and duplicate edge cases.",
            )
            sub.add_argument(
                "--missing-date",
                type=str,
                default=None,
                help="Omit events on YYYY-MM-DD to simulate a missing partition.",
            )
        if name == "refresh":
            sub.add_argument(
                "--skip-checks",
                action="store_true",
                help="Bypass the pre-publish integrity gate.",
            )
        if name == "run":
            sub.add_argument(
                "--clean-seed",
                action="store_true",
                help="Seed only clean records instead of injecting dirty edge cases.",
            )
            sub.add_argument(
                "--strict",
                action="store_true",
                help="Abort on validation failure instead of filtering caught dirty rows.",
            )
            sub.add_argument(
                "--missing-date",
                type=str,
                default=None,
                help="Omit events on YYYY-MM-DD to simulate a missing partition.",
            )

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    conn = connect_db(args.db, enforce_foreign_keys=False)

    try:
        if args.command == "init":
            init_db(conn)
            print(f"Initialized schema in {args.db}")
            return 0

        if args.command == "seed":
            init_db(conn)
            counts = seed_sample_data(
                conn,
                include_dirty=args.include_dirty,
                drop_event_date=args.missing_date,
            )
            print(f"Seeded tables in {args.db}: {counts}")
            return 0

        if args.command == "check":
            report = run_checks(conn)
            print(format_report(report))
            return 0 if report.passed else 1

        if args.command == "clean":
            removed = clean_dirty_rows(conn)
            print(f"Filtered invalid/duplicate rows: {removed}")
            return 0

        if args.command == "refresh":
            try:
                report = refresh_summaries(conn, skip_checks=args.skip_checks)
            except ValidationError as exc:
                print(format_report(exc.report))
                print(f"Aborted summary refresh: {exc}", file=sys.stderr)
                return 1
            if not args.skip_checks:
                print(format_report(report))
            print(f"Refreshed summary tables in {args.db}")
            return 0

        if args.command == "show":
            print(format_summary_preview(conn))
            return 0

        if args.command == "run":
            init_db(conn)
            counts = seed_sample_data(
                conn,
                include_dirty=not args.clean_seed,
                drop_event_date=args.missing_date,
            )
            print(f"Seeded raw tables: {counts}")

            initial_report = run_checks(conn)
            print(format_report(initial_report))

            if not initial_report.passed:
                if args.strict:
                    print("Aborted summary refresh because --strict gate is enabled.", file=sys.stderr)
                    return 1
                removed = clean_dirty_rows(conn)
                print(f"\nFiltered caught dirty rows: {removed}")
                try:
                    post_clean_report = refresh_summaries(conn)
                except ValidationError as exc:
                    print(format_report(exc.report))
                    print(f"Aborted summary refresh: {exc}", file=sys.stderr)
                    return 1
                print(format_report(post_clean_report))
            else:
                refresh_summaries(conn, skip_checks=True)

            print(format_summary_preview(conn))
            return 0

        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
