"""Markdown audit tables."""

from collections.abc import Iterable
from html import escape

from ..schemas import AuditReport
from .common import FOOTER, HEADERS, SUMMARY, groups, rows, summary


def _table(headers: tuple[str, ...], data: Iterable[tuple[str, ...]]) -> str:
    def cell(text: str) -> str:
        return escape(text, quote=False).replace("\\", "\\\\").replace("|", r"\|").replace("\n", "<br>")

    return "\n".join("| " + " | ".join(map(cell, row)) + " |"
                     for row in (headers, ("---",) * len(headers), *data))


def render_markdown(report: AuditReport) -> str:
    """Render Markdown summary and issue tables."""
    parts = [f"# {escape(report.tool_name)} audit — {escape(report.main_file)}",
             "## Summary", _table(SUMMARY, summary(report))]
    cells = report.summary.table_cells
    if cells.checked or cells.skipped:
        parts.append(f"Table cells checked {cells.checked} ({cells.matched} matched, "
                     f"{cells.mismatched} mismatched), skipped {cells.skipped} ({cells.ambiguous} ambiguous).")
    for title, _, issues in groups(report):
        parts.extend((f"## {title}", _table(HEADERS, rows(issues))))
    return "\n\n".join([*parts, FOOTER]) + "\n"
