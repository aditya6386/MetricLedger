from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CHECKS_PATH = Path(__file__).resolve().parent.parent / "sql" / "checks.sql"

_CHECK_HEADER_RE = re.compile(
    r"^--\s*check:\s*(?P<name>[a-zA-Z0-9_]+)\s*\|\s*(?P<severity>error|warning)\s*\|\s*(?P<description>.+)$"
)


@dataclass(frozen=True)
class CheckDefinition:
    name: str
    severity: str
    description: str
    sql: str


@dataclass(frozen=True)
class CheckResult:
    name: str
    severity: str
    description: str
    passed: bool
    violation_count: int
    samples: list[tuple[str, str]]


@dataclass(frozen=True)
class ValidationReport:
    results: list[CheckResult]

    @property
    def passed(self) -> bool:
        return all(r.passed or r.severity != "error" for r in self.results)

    @property
    def failed_checks(self) -> list[CheckResult]:
        return [r for r in self.results if not r.passed]

    @property
    def total_violations(self) -> int:
        return sum(r.violation_count for r in self.results)


class ValidationError(RuntimeError):
    """Raised when one or more blocking integrity checks fail."""

    def __init__(self, report: ValidationReport) -> None:
        self.report = report
        failed_names = ", ".join(f"{r.name} ({r.violation_count})" for r in report.failed_checks)
        super().__init__(f"Integrity gate failed: {failed_names}")


def load_checks(checks_path: Path = DEFAULT_CHECKS_PATH) -> list[CheckDefinition]:
    """Parse named SQL check definitions from checks.sql."""
    text = checks_path.read_text(encoding="utf-8")
    checks: list[CheckDefinition] = []
    current_meta: tuple[str, str, str] | None = None
    sql_lines: list[str] = []

    for line in text.splitlines():
        match = _CHECK_HEADER_RE.match(line.strip())
        if match:
            if current_meta is not None:
                sql = "\n".join(sql_lines).strip()
                if sql:
                    checks.append(CheckDefinition(*current_meta, sql=sql))
                sql_lines = []
            current_meta = (
                match.group("name"),
                match.group("severity"),
                match.group("description").strip(),
            )
        elif current_meta is not None:
            sql_lines.append(line)

    if current_meta is not None:
        sql = "\n".join(sql_lines).strip()
        if sql:
            checks.append(CheckDefinition(*current_meta, sql=sql))

    return checks


def run_checks(
    conn: sqlite3.Connection,
    checks_path: Path = DEFAULT_CHECKS_PATH,
    sample_limit: int = 5,
) -> ValidationReport:
    """Execute all SQL integrity checks and return a ValidationReport."""
    definitions = load_checks(checks_path)
    results: list[CheckResult] = []

    for check in definitions:
        rows = conn.execute(check.sql).fetchall()
        samples = [(str(row[0]), str(row[1])) for row in rows[:sample_limit]]
        results.append(
            CheckResult(
                name=check.name,
                severity=check.severity,
                description=check.description,
                passed=len(rows) == 0,
                violation_count=len(rows),
                samples=samples,
            )
        )

    return ValidationReport(results=results)


def format_report(report: ValidationReport) -> str:
    """Format a ValidationReport for terminal output."""
    lines = ["Integrity Check Results:"]
    for result in report.results:
        status = "PASS" if result.passed else "FAIL"
        lines.append(f"  [{status}] {result.name}: {result.violation_count} violation(s)")
        for key, detail in result.samples:
            lines.append(f"         -> key={key} ({detail})")
    overall = "PASSED" if report.passed else "FAILED"
    lines.append(
        f"Gate status: {overall} ({len(report.failed_checks)} failed check(s), "
        f"{report.total_violations} total violation(s))"
    )
    return "\n".join(lines)
