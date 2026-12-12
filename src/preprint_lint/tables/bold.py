"""Check emphasis against numeric extrema."""
from ..schemas import Severity, TableMismatch
from .latex_tables import Table, direction


def check_bold(table: Table, *, consolidate: bool = False) -> list[TableMismatch]:
    """Flag bold non-winners while allowing ties."""
    issues = []
    for i, header in enumerate(table.headers[1:], 1):
        values = [(r[0].text, r[i]) for r in table.rows if len(r) > i and r[i].value is not None]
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
