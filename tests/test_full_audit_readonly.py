"""Check the whole fixture, including binary assets and log exports."""

from datetime import UTC, datetime
from hashlib import sha256

from typer.testing import CliRunner

from preprint_lint.audit import readonly_guard, run_full_audit
from preprint_lint.cli import app


def test_readonly(sample_paper_dir, mock_clients, tmp_path):
    def hashes():
        return {p: sha256(p.read_bytes()).digest() for p in sample_paper_dir.rglob("*") if p.is_file()}

    before = hashes()
    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    with readonly_guard(sample_paper_dir):
        report = run_full_audit(sample_paper_dir, "main.tex", clients=mock_clients,
                                generated_at=timestamp)
        assert report.generated_at == timestamp and not report.summary.offline
        assert {i.kind for i in report.citation_issues} >= {
            "year_mismatch", "venue_mismatch", "unmatched_entry",
        }
        assert report.table_mismatches and report.ref_issues
        assert set(report.summary.files_scanned) == {
            "main.tex", "sections/method.tex", "refs.bib", "logs/metrics.json",
            "logs/results.csv", "logs/eval_stdout.log",
        }
        assert hashes() == before
        for fmt in ("markdown", "html", "json", "sarif"):
            out = tmp_path / f"report.{fmt}"
            result = CliRunner().invoke(app, ["audit", str(sample_paper_dir), "--offline",
                                              "--format", fmt, "--output", str(out)])
            assert result.exit_code == 1 and not result.stdout
            assert out.read_text(encoding="utf-8") and "\x1b" not in out.read_text(encoding="utf-8")
            assert hashes() == before


def test_fixed_offline(sample_paper_dir):
    root = sample_paper_dir.with_name("sample_paper_fixed")
    report = run_full_audit(root, "main.tex", offline=True)
    assert report.summary.errors == report.summary.warnings == 0
