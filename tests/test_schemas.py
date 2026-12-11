from datetime import timedelta

import pytest
from pydantic import ValidationError

from preprint_lint.schemas import (
    AuditReport,
    AuditSummary,
    CitationIssue,
    RefIssue,
    Severity,
    SourceLocation,
    TableMismatch,
)


def test_severity_rank() -> None:
    assert Severity.info.rank < Severity.warning.rank < Severity.error.rank


def test_report_round_trip_and_counts() -> None:
    location = SourceLocation(file="main.tex", line=13)
    citation = CitationIssue(
        kind="undefined_citation", key="zhang2024moevla", severity=Severity.error,
        message="Unknown key", location=location,
    )
    table = TableMismatch(
        kind="rounding_drift", severity=Severity.warning, message="Expected 87.3",
        paper_value="87.4", log_value="0.8734",
    )
    refs = [
        RefIssue(kind="unused_label", severity=Severity.info, message="Unused"),
        RefIssue(kind="undefined_ref", severity=Severity.error, message="Missing"),
    ]
    summary = AuditSummary.from_issues(
        [citation], [table], refs, files_scanned=["main.tex"], offline=True,
    )
    assert summary == AuditSummary(
        errors=2, warnings=1, infos=1, citations=1, tables=1, refs=2,
        files_scanned=["main.tex"], offline=True,
    )
    report = AuditReport(
        paper_root=".", main_file="main.tex", generated_at="2026-01-01T01:00:00+01:00",
        citation_issues=[citation], table_mismatches=[table], ref_issues=refs,
        summary=summary,
    )
    assert report.generated_at.utcoffset() == timedelta(0)
    assert report.all_issues() == [citation, table, *refs]
    assert report.max_severity() is Severity.error
    assert AuditReport.model_validate_json(report.model_dump_json()) == report


def test_empty_report() -> None:
    report = AuditReport(
        paper_root=".", main_file="main.tex", summary=AuditSummary.from_issues([], [], [])
    )
    assert report.summary == AuditSummary()
    assert report.all_issues() == []
    assert report.max_severity() is None


def test_invalid_location() -> None:
    with pytest.raises(ValidationError):
        SourceLocation(file="main.tex", line=0)
    with pytest.raises(ValidationError):
        SourceLocation.model_validate({"file": "main.tex", "typo": 1})
