"""Run the read-only numeric audit."""
import os
from pathlib import Path

from ..schemas import TableMatch, TableMismatch, TableSummary
from ..texsource import load_paper
from .bold import check_bold
from .latex_tables import extract_tables
from .logs import Paths, load_logs
from .matcher import Aliases, match_table
from .prose import check_prose


class TableAuditResult(list[TableMismatch]):
    """List-compatible findings with numeric cell coverage."""

    def __init__(self) -> None:
        super().__init__()
        self.matches: list[TableMatch] = []
        self.summary = TableSummary()


def run_table_audit(paper_root: str | Path, main_tex: str | Path, log_paths: Paths | None = None,
                    *, rounding_tolerance: float = 1.0,
                    aliases: Aliases | None = None,
                    relative_sources: bool = False) -> TableAuditResult:
    """Audit tables and prose using local logs, defaulting to the paper's logs directory."""
    root = Path(paper_root)
    main = Path(main_tex)
    if not main.is_absolute() and main.is_relative_to(root):
        main = main.relative_to(root)
    paper = load_paper(main, root)
    tables = extract_tables(paper)
    logs = load_logs(root / "logs" if log_paths is None else log_paths)
    if relative_sources:
        for record in logs:
            record.source = Path(os.path.relpath(record.source, root)).as_posix()
    issues = TableAuditResult()
    for table in tables:
        issues.extend(match_table(table, logs, rounding_tolerance, aliases, issues.summary, issues.matches))
        issues.extend(check_bold(table, consolidate=True))
    issues.extend(check_prose(paper, tables, logs, aliases))
    return issues
