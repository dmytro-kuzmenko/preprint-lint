"""Check emphasis against numeric extrema."""
import re

from ..schemas import Severity, TableMismatch
from .latex_tables import Table, direction


MARKER = re.compile(
    r"\\textsuperscript\s*\{((?:[^{}]|\{[^{}]*\})+)\}"
    r"|\^\s*\{?(\*|\\d?dag(?:ger)?\b|[†‡])\}?|(\\d?dag(?:ger)?\b|[†‡])")
REFERENCE = re.compile(
    r"\b(?:reference|oracle|upper[- ]bound|off[- ]device|api|proprietary|closed|"
    r"privileged|not comparable)\b", re.I)


def _marker(match: re.Match[str]) -> str:
    token = next(g for g in match.groups() if g).strip("$^{} ")
    return {r"\dag": "†", r"\dagger": "†", r"\ddag": "‡", r"\ddagger": "‡"}.get(token, token)


def _references(notes: str) -> set[str]:
    markers = list(MARKER.finditer(notes))
    result = set()
    for i, marker in enumerate(markers):
        end = markers[i+1].start() if i+1 < len(markers) else len(notes)
        explanation = re.split(r"[.;]", notes[marker.end():end], maxsplit=1)[0].lstrip("$} ")
        if REFERENCE.search(explanation):
            result.add(_marker(marker))
    return result


def check_bold(table: Table, *, consolidate: bool = False) -> list[TableMismatch]:
    """Flag bold non-winners while allowing ties."""
    issues = []
    references = _references(table.caption + "\n" + table.notes)
    rows = [row for row in table.rows
            if not re.search(r"\b(?:oracle|upper[- ]bound)\b", row[0].text, re.I)
            and not any(_marker(m) in references for m in MARKER.finditer(row[0].raw))]
    for i, header in enumerate(table.headers[1:], 1):
        values = [(r[0].text, r[i]) for r in rows if len(r) > i and r[i].value is not None]
        if not values:
            continue
        order = direction(header)
        if order == "unknown":
            issues.append(TableMismatch(
                severity=Severity.info, kind="unparseable_cell", table_label=table.label,
                column=header, location=values[0][1].location,
                message=f"Skipped bold check for {header} because its direction is unknown."))
            continue
        best = (min if order == "min" else max)(c.value for _, c in values)
        winners = [(n, c) for n, c in values if c.value == best]
        wrong = [(n, c) for n, c in values if c.bold and c.value != best]
        missing = wrong and not any(c.bold for _, c in winners)
        summary = f"{', '.join(n for n, _ in winners)} scored best at {best}"
        if missing:
            summary += " and the best score is not bold"
        for name, cell in wrong:
            issues.append(TableMismatch(
                severity=Severity.warning, kind="bold_not_best", table_label=table.label,
                row=name, column=header, location=cell.location, paper_value=str(cell.value),
                message=f"{name} has a bold {header} value of {cell.value}. {summary}."))
        if missing and not consolidate:
            name, cell = winners[0]
            issues.append(TableMismatch(
                severity=Severity.info, kind="bold_not_best", table_label=table.label,
                row=name, column=header, location=cell.location, paper_value=str(best),
                message=summary + "."))
    return issues
