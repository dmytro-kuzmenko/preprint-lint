"""Verify every fixture byte survives auditing and serialization."""

from hashlib import sha256
from pathlib import Path

from preprint_lint.refs import run_ref_audit
from preprint_lint.report import render
from preprint_lint.schemas import AuditReport, AuditSummary


def test_all_inputs_unchanged(sample_paper_dir: Path) -> None:
    def snapshot() -> dict[Path, str]:
        return {p: sha256(p.read_bytes()).hexdigest()
                for p in sample_paper_dir.rglob("*") if p.is_file()}

    before = snapshot()
    issues = run_ref_audit(sample_paper_dir, "main.tex")
    assert snapshot() == before
    report = AuditReport(paper_root=str(sample_paper_dir), main_file="main.tex",
                         ref_issues=issues, summary=AuditSummary.from_issues([], [], issues))
    for fmt in ("markdown", "html", "sarif", "json"):
        assert render(report, fmt)
        assert snapshot() == before
