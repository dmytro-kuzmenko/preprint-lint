"""Structural audit entry point."""

from pathlib import Path

from ..schemas import RefIssue
from ..texsource import load_paper
from .labels import check_labels
from .notation import check_notation
from .overleaf import check_assets


def run_ref_audit(paper_root: Path | str, main_tex: Path | str) -> list[RefIssue]:
    """Audit the paper in source order and return findings sorted by location."""
    root, main = Path(paper_root), Path(main_tex)
    if not main.is_absolute() and main.is_relative_to(root):
        main = main.relative_to(root)
    paper = load_paper(main, root)
    issues = [*check_labels(paper), *check_notation(paper), *check_assets(paper)]

    def order(issue: RefIssue) -> tuple[str, int, str]:
        loc = issue.location
        return (loc.file if loc else "", (loc.line or 0) if loc else 0, issue.kind)

    return sorted(issues, key=order)
