"""Shared categories and presentation rows."""

from collections import Counter
from collections.abc import Iterator, Sequence

from ..schemas import AuditReport, CitationIssue, RefIssue, Severity, TableMismatch

Issue = CitationIssue | TableMismatch | RefIssue
SUMMARY = ("Category", "Errors", "Warnings", "Infos")
HEADERS = ("Severity", "Location", "Kind", "Message", "Expected", "Found", "Suggestion")
FOOTER = "Read-only guarantee — LaTeX and BibTeX inputs are never modified."


def groups(report: AuditReport) -> Iterator[tuple[str, str, Sequence[Issue]]]:
    yield "Citations", "CIT", report.citation_issues
    yield "Tables", "TAB", report.table_mismatches
    yield "References", "REF", report.ref_issues


def summary(report: AuditReport) -> Iterator[tuple[str, ...]]:
    for title, _, issues in groups(report):
        counts = Counter(i.severity for i in issues)
        yield title, *(str(counts[s]) for s in Severity)


def rows(issues: Sequence[Issue]) -> Iterator[tuple[str, ...]]:
    for issue in sorted(issues, key=lambda i: -i.severity.rank):
        loc = issue.location
        location = loc.file if loc else ""
        if loc and loc.line:
            location += f":{loc.line}"
        if isinstance(issue, TableMismatch):
            details = issue.log_value, issue.paper_value, None
        elif isinstance(issue, CitationIssue):
            details = issue.expected, issue.found, issue.suggestion
        else:
            details = None, None, issue.suggestion
        yield str(issue.severity), location, issue.kind, issue.message, *(x or "" for x in details)
