from hashlib import sha256
from pathlib import Path

from preprint_lint.tables import run_table_audit

ROOT = Path(__file__).parent / "fixtures" / "sample_paper"


def snapshot() -> dict[Path, str]:
    return {p: sha256(p.read_bytes()).hexdigest() for p in ROOT.rglob("*") if p.is_file()}


def test_read_only() -> None:
    before = snapshot()
    run_table_audit(ROOT, "main.tex")
    assert snapshot() == before


def test_fixture_findings() -> None:
    issues = run_table_audit(ROOT, "main.tex")
    assert issues.summary.model_dump() == {
        "checked": 6, "matched": 4, "mismatched": 2, "skipped": 0, "ambiguous": 0,
    }
    assert sorted(
        (i.location.file, i.location.line, i.kind, i.row, i.paper_value, i.log_value)
        for i in issues if i.severity != "info"
    ) == [
        ("main.tex", 20, "prose_claim_mismatch", None, "6.1", "5.0"),
        ("main.tex", 30, "bold_not_best", "Dense", "18.0", None),
        ("main.tex", 31, "value_mismatch", "Shared", "79.0", "84.0"),
        ("main.tex", 32, "rounding_drift", "Ours", "87.4", "87.3"),
    ]
    assert next(i.column for i in issues if i.kind == "bold_not_best") == "Latency (ms) ↓"
