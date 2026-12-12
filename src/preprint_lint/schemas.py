"""Shared audit models for the CLI and MCP server."""

from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from enum import Enum
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PositiveInt, field_validator

from . import __version__


class Severity(str, Enum):
    error = "error"
    warning = "warning"
    info = "info"

    def __str__(self) -> str:
        return self.value

    @property
    def rank(self) -> int:
        return ("info", "warning", "error").index(self.value)


class _Model(BaseModel):
    model_config = ConfigDict(frozen=False, extra="forbid")


class SourceLocation(_Model):
    file: str = Field(description="Path relative to the paper root")
    line: PositiveInt | None = None
    column: int | None = None
    end_line: PositiveInt | None = None
    snippet: str | None = None


class _Issue(_Model):
    model_config = ConfigDict(validate_assignment=True)
    severity: Severity
    message: str
    location: SourceLocation | None = None


class CitationIssue(_Issue):
    kind: Literal[
        "undefined_citation", "unused_bib_entry", "duplicate_bib_key",
        "missing_doi", "unmatched_entry", "year_mismatch", "venue_mismatch",
        "title_mismatch", "author_mismatch", "lookup_failed",
    ]
    key: str
    expected: str | None = None
    found: str | None = None
    source: str | None = None
    suggestion: str | None = None


class TableMatch(_Model):
    table_label: str | None
    row: str
    column: str
    log_source: str
    log_key: str
    context: dict[str, str]
    candidate_count: int
    std: bool = False


class TableMismatch(_Issue):
    kind: Literal[
        "value_mismatch", "rounding_drift", "bold_not_best",
        "ambiguous_log_match", "missing_in_logs", "prose_claim_mismatch", "unparseable_cell",
    ]
    table_label: str | None = None
    row: str | None = None
    column: str | None = None
    paper_value: str | None = None
    log_value: str | None = None
    log_source: str | None = None
    log_key: str | None = None
    candidate_count: int | None = None
    tolerance: float | None = None


class RefIssue(_Issue):
    kind: Literal[
        "undefined_ref", "unused_label", "duplicate_label", "numbering_gap",
        "float_not_referenced", "inconsistent_notation", "overleaf_hostile",
        "missing_asset",
    ]
    name: str | None = None
    suggestion: str | None = None


class TableSummary(_Model):
    checked: int = 0
    matched: int = 0
    mismatched: int = 0
    skipped: int = 0
    ambiguous: int = 0


class AuditSummary(_Model):
    table_cells: TableSummary = Field(default_factory=TableSummary)
    errors: int = 0
    warnings: int = 0
    infos: int = 0
    citations: int = 0
    tables: int = 0
    refs: int = 0
    files_scanned: list[str] = Field(default_factory=list)
    offline: bool = False

    @classmethod
    def from_issues(
        cls,
        citation_issues: Sequence[CitationIssue],
        table_mismatches: Sequence[TableMismatch],
        ref_issues: Sequence[RefIssue],
        *,
        files_scanned: Sequence[str] = (),
        offline: bool = False,
    ) -> Self:
        counts = Counter(
            issue.severity
            for group in (citation_issues, table_mismatches, ref_issues)
            for issue in group
        )
        return cls(
            errors=counts[Severity.error],
            warnings=counts[Severity.warning],
            infos=counts[Severity.info],
            citations=len(citation_issues),
            tables=len(table_mismatches),
            refs=len(ref_issues),
            files_scanned=list(files_scanned),
            offline=offline,
        )


class AuditReport(_Model):
    tool_name: str = "preprint-lint"
    tool_version: str = __version__
    generated_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
    paper_root: str
    main_file: str
    citation_issues: list[CitationIssue] = Field(default_factory=list)
    table_matches: list[TableMatch] = Field(default_factory=list)
    table_mismatches: list[TableMismatch] = Field(default_factory=list)
    ref_issues: list[RefIssue] = Field(default_factory=list)
    summary: AuditSummary

    @field_validator("generated_at")
    @classmethod
    def normalize_utc(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)

    def all_issues(self) -> list[CitationIssue | TableMismatch | RefIssue]:
        return [*self.citation_issues, *self.table_mismatches, *self.ref_issues]

    def max_severity(self) -> Severity | None:
        return max((i.severity for i in self.all_issues()), key=lambda s: s.rank, default=None)


class BibEntry(_Model):
    key: str
    entry_type: str
    fields: dict[str, str]
    location: SourceLocation
    field_lines: dict[str, int] = Field(default_factory=dict)

    @property
    def line(self) -> int | None:
        return self.location.line

    @property
    def title(self) -> str:
        return self.fields.get("title", "")


class Citation(_Model):
    key: str
    command: str
    location: SourceLocation


class PaperMetadata(_Model):
    work_type: str | None = None
    title: str
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    source: str
    url: str | None = None
