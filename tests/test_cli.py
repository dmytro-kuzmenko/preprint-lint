"""CLI report and exit status contracts."""

import json

import pytest
from typer.testing import CliRunner

from preprint_lint.cli import app
from preprint_lint.schemas import AuditReport

runner = CliRunner()


@pytest.mark.parametrize("command", ["audit", "bib", "tables", "refs"])
@pytest.mark.parametrize("fmt", ["markdown", "html", "sarif", "json"])
def test_reports(command, fmt, sample_paper_dir):
    result = runner.invoke(app, [command, str(sample_paper_dir), "--offline", "--format", fmt])
    assert result.exit_code == (0 if command == "tables" else 1), result.output
    assert "Warnings" in result.stderr and "\x1b" not in result.stdout
    body = result.stdout
    if fmt == "markdown":
        assert body.startswith("# preprint-lint audit")
        if command in ("audit", "tables"):
            assert "6 (4 matched, 2 mismatched)" in body
    elif fmt == "html":
        assert body.startswith("<!doctype html>") and "<style>" in body and "</html>" in body
    elif fmt == "sarif":
        assert json.loads(body)["version"] == "2.1.0"
    else:
        report = AuditReport.model_validate_json(body)
        assert report.summary.offline and str(sample_paper_dir) not in body
        for name, issues in (("bib", report.citation_issues), ("tables", report.table_mismatches),
                             ("refs", report.ref_issues)):
            assert bool(issues) == (command in ("audit", name))
        if report.citation_issues:
            assert {(i.kind, i.key) for i in report.citation_issues} >= {
                ("undefined_citation", "zhang2024moevla"), ("unused_bib_entry", "kingma2014adam"),
                ("missing_doi", "deng2009imagenet"),
            }
        if report.table_mismatches:
            assert {i.kind for i in report.table_mismatches} == {
                "value_mismatch", "rounding_drift", "bold_not_best", "prose_claim_mismatch",
            }
        if report.ref_issues:
            assert {(i.kind, i.location.file, i.location.line) for i in report.ref_issues} >= {
                ("undefined_ref", "main.tex", 21), ("unused_label", "sections/method.tex", 1),
                ("duplicate_label", "main.tex", 48), ("float_not_referenced", "main.tex", 42),
                ("inconsistent_notation", "sections/method.tex", 2),
                ("missing_asset", "main.tex", 54),
                *(("overleaf_hostile", "main.tex", n) for n in (51, 52, 53, 55)),
            }


@pytest.mark.parametrize("threshold,code", [("never", 0), ("error", 0), ("warning", 1), ("bad", 2)])
def test_warning_threshold(sample_paper_dir, tmp_path, threshold, code):
    result = runner.invoke(app, ["tables", str(sample_paper_dir / "main.tex"), "--logs", str(tmp_path),
                                 "--offline", "--fail-on", threshold])
    assert result.exit_code == code, result.output


def make_link(link, target):
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlinks unavailable: {exc}")


def test_output_safety(sample_paper_dir, tmp_path):
    link = tmp_path / "report.md"
    make_link(link, tmp_path / "paper.tex")
    for path in [link, *(tmp_path / f"report.{ext}" for ext in ("TeX", "bib", "bbl", "sty", "cls"))]:
        result = runner.invoke(app, ["audit", str(sample_paper_dir), "--offline", "--output", str(path)])
        assert result.exit_code == 2
        assert not path.exists()


def test_log_options(sample_paper_dir):
    logs = sample_paper_dir / "logs"
    result = runner.invoke(app, ["tables", str(sample_paper_dir), "--main", "main.tex",
                                 "--logs", str(logs / "metrics.json"), "--logs", str(logs / "results.csv"),
                                 "--tolerance", "0", "--fail-on", "never", "--format", "json"])
    assert result.exit_code == 0
    report = AuditReport.model_validate_json(result.stdout)
    assert "logs/eval_stdout.log" not in report.summary.files_scanned
    assert any(i.tolerance == 0 for i in report.table_mismatches)


def test_existing_inputs(sample_paper_dir, tmp_path):
    for name in ("figures/plot.png", "logs/results.csv"):
        link = tmp_path / "out"
        make_link(link, sample_paper_dir / name)
        result = runner.invoke(app, ["audit", str(sample_paper_dir), "--offline", "--output", str(link)])
        assert result.exit_code == 2
        link.unlink()


@pytest.mark.parametrize("command", ["audit", "bib"])
def test_strict_doi(command, sample_paper_dir):
    result = runner.invoke(app, [command, str(sample_paper_dir), "--offline",
                                 "--strict-doi", "--format", "json", "--fail-on", "never"])
    assert result.exit_code == 0
    issues = AuditReport.model_validate_json(result.stdout).citation_issues
    missing = [i for i in issues if i.kind == "missing_doi"]
    assert len(missing) == 8 and all(i.severity == "warning" for i in missing)


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_version_flag(flag):
    from importlib.metadata import version

    result = runner.invoke(app, [flag])
    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == f"preprint-lint {version('preprint-lint')}"


def test_version_command_matches_flag():
    assert runner.invoke(app, ["version"]).stdout == runner.invoke(app, ["--version"]).stdout.removeprefix("preprint-lint ")
