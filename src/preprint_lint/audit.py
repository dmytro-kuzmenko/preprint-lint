"""Compose local checks and optional bibliography lookups."""

import math
import os
import re
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import file_digest
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from .bib import verifier
from .bib.parser import discover_bibliographies
from .refs.audit import run_ref_audit
from .refs.overleaf import graphic_paths
from .schemas import AuditReport, AuditSummary
from .tables.audit import TableAuditResult, run_table_audit
from .tables.logs import Paths, log_files
from .tables.matcher import Aliases
from .texsource import load_paper, strip_comments

CHECKS = ("bib", "tables", "refs")
PROTECTED = {".tex", ".bib", ".bbl", ".sty", ".cls"}
Format = Literal["markdown", "html", "sarif", "json"]


def resolve_paper(paper: str | Path, main: str | Path | None = None) -> tuple[Path, Path]:
    """Locate a main document inside the paper directory."""
    path = Path(paper).resolve()
    if path.is_file() and path.suffix.lower() == ".tex":
        root = path.parent
        main = main or path
    elif path.is_dir():
        root = path
    else:
        raise ValueError(f"Expected a paper directory or .tex file: {path}")
    if main is None:
        main = root / "main.tex"
        if not main.is_file():
            candidates = [
                p for p in root.rglob("*.tex")
                if p.resolve().is_relative_to(root) and p.is_file()
                and re.search(r"\\documentclass\b", strip_comments(p.read_text(encoding="utf-8")))
            ]
            if len(candidates) != 1:
                raise ValueError("Cannot identify a unique main document. Use --main.")
            main = candidates[0]
    target = (root / main).resolve()
    if not target.is_file() or target.suffix.lower() != ".tex" or not target.is_relative_to(root):
        raise ValueError(f"Expected a .tex file inside {root}: {target}")
    return root, target


@contextmanager
def readonly_guard(root: str | Path) -> Iterator[None]:
    """Detect changes to paper sources, including additions and removals."""
    def snapshot() -> dict[Path, str]:
        hashes = {}
        for path in Path(root).rglob("*"):
            if path.suffix.lower() in PROTECTED and path.is_file():
                with path.open("rb") as stream:
                    hashes[path] = file_digest(stream, "sha256").hexdigest()
        return hashes

    before = snapshot()
    try:
        yield
    finally:
        if snapshot() != before:
            raise RuntimeError("Paper sources changed during audit")


def run_full_audit(
    paper_root: str | Path, main_tex: str | Path, *, logs: Paths | None = None,
    strict_doi: bool = False, offline: bool = False, cache_dir: Path | None = None,
    clients: verifier.Clients | None = None,
    sources: Collection[str] = verifier.SOURCES, rounding_tolerance: float = 1.0,
    aliases: Aliases | None = None, checks: Collection[str] = CHECKS,
    generated_at: datetime | None = None, disabled_sources: set[str] | None = None,
) -> AuditReport:
    """Run selected checks with root-relative report paths."""
    if unknown := set(checks) - set(CHECKS):
        raise ValueError(f"Unknown checks: {sorted(unknown)}")
    if not math.isfinite(rounding_tolerance) or rounding_tolerance < 0:
        raise ValueError("Tolerance must be finite and nonnegative")
    main = Path(main_tex)
    if not main.is_absolute() and main.is_relative_to(paper_root):
        main = main.relative_to(paper_root)
    root, main = resolve_paper(paper_root, main)
    paper = load_paper(main, root)
    files = {f.path_rel for f in paper.files}

    def relative(path: str | Path) -> str:
        return Path(os.path.relpath(path, root)).as_posix()

    citations, tables, refs = [], TableAuditResult(), []
    if "bib" in checks:
        files.update(relative(p) for p in discover_bibliographies(paper) if p.is_file())
        citations = verifier.run_bib_audit(
            root, main, offline, cache_dir=cache_dir, clients=clients,
            strict_doi=strict_doi, sources=sources, disabled_sources=disabled_sources,
        )
    if "tables" in checks:
        paths = list(log_files(root / "logs" if logs is None else logs))
        files.update(map(relative, paths))
        tables = run_table_audit(root, main, paths, rounding_tolerance=rounding_tolerance,
                                 aliases=aliases, relative_sources=True)
    if "refs" in checks:
        refs = run_ref_audit(root, main)
    summary = AuditSummary.from_issues(citations, tables, refs, files_scanned=sorted(files),
                                       offline=offline)
    summary.table_cells = tables.summary
    return AuditReport(
        paper_root=".", main_file=relative(main), generated_at=generated_at or datetime.now(UTC),
        citation_issues=citations, table_matches=tables.matches, table_mismatches=tables, ref_issues=refs,
        summary=summary,
    )


def write_report(path: Path, content: str, report: AuditReport, root: Path) -> None:
    """Reject source paths and replace reports without following hard links."""
    target = path.resolve()
    if (path.suffix.lower() in PROTECTED or target.suffix.lower() in PROTECTED
            or any(target == (root / f).resolve() for f in report.summary.files_scanned)
            or (target.exists() and (not target.is_file() or target.stat().st_nlink > 1))):
        raise ValueError(f"Refusing unsafe output path: {path}")
    if target.exists():
        paper = load_paper(Path(report.main_file), root)
        if any(p.resolve() == target for p in graphic_paths(paper)):
            raise ValueError(f"Refusing to overwrite an input graphic: {path}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False, mode="w", encoding="utf-8") as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(content)
            tmp.close()
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
