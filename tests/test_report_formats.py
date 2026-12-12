"""Offline checks for all report formats."""

import json
import re
from pathlib import Path, PureWindowsPath

import pytest

from preprint_lint.report import (
    render, render_html, render_json, render_markdown, render_sarif, to_json,
)
from preprint_lint.schemas import (
    AuditReport, AuditSummary, CitationIssue, RefIssue, SourceLocation, TableMismatch,
)


@pytest.fixture
def report() -> AuditReport:
    citations = [CitationIssue(kind="undefined_citation", key="abc", severity="error",
                               message="a | <script>", suggestion='use "A&B"',
                               location=SourceLocation(file=r"sections\intro 1.tex", line=4))]
    tables = [TableMismatch(kind="value_mismatch", severity="warning", message="different",
                            log_value="4", paper_value="5",
                            location=SourceLocation(file="/work/paper/results.tex"))]
    refs = [RefIssue(kind="unused_label", severity="info", message="unused") for _ in range(2)]
    return AuditReport(paper_root="/work/paper", main_file="main.tex",
                       generated_at="2026-01-01T00:00:00Z",
                       citation_issues=citations, table_mismatches=tables, ref_issues=refs,
                       summary=AuditSummary.from_issues(citations, tables, refs))


def test_markdown(report: AuditReport) -> None:
    md = render(report, "markdown")
    assert md == render_markdown(report)
    assert "## Summary" in md
    assert "| Citations | 1 | 0 | 0 |" in md
    assert "| Tables | 0 | 1 | 0 |" in md
    assert "| References | 0 | 0 | 2 |" in md
    assert r"a \| &lt;script&gt;" in md
    assert "| 4 | 5 |" in md


def test_standalone_html(report: AuditReport) -> None:
    report.main_file = "<bad>.tex"
    html = render(report, "html")
    assert html == render_html(report)
    assert "<style>" in html and "&lt;bad&gt;.tex" in html
    assert "a | &lt;script&gt;" in html and "a | <script>" not in html
    assert "use &quot;A&amp;B&quot;" in html
    assert not re.search(r"""(?:href|src)\s*=\s*["']?https?://""", html, re.I)


def test_native_json(report: AuditReport) -> None:
    data = render(report, "json")
    assert data == render_json(report)
    assert AuditReport.model_validate_json(data) == report


@pytest.mark.parametrize("prefix", ["", "paper/", "papers/sub"])
def test_sarif(report: AuditReport, prefix: str) -> None:
    doc = render_sarif(report, uri_prefix=prefix)
    assert doc == json.loads(to_json(report, uri_prefix=prefix))
    if not prefix:
        assert doc == json.loads(render(report, "sarif"))
    assert doc["$schema"].startswith("https://")
    assert doc["version"] == "2.1.0"
    run, = doc["runs"]
    assert run["originalUriBaseIds"]["%SRCROOT%"]["uri"]
    driver = run["tool"]["driver"]
    assert driver["name"] == report.tool_name and driver["version"] == report.tool_version
    assert driver["informationUri"].startswith("https://")
    rules = driver["rules"]
    assert len({rule["id"] for rule in rules}) == len(rules) == 3
    levels = {"error", "warning", "note"}
    for rule in rules:
        assert rule["name"] and rule["shortDescription"]["text"]
        assert rule["defaultConfiguration"]["level"] in levels
        assert rule["properties"]["tags"]
    fingerprints = set()
    paths = ["sections/intro%201.tex", "results.tex", "main.tex", "main.tex"]
    for result, issue, path in zip(run["results"], report.all_issues(), paths, strict=True):
        assert 0 <= result["ruleIndex"] < len(rules)
        assert rules[result["ruleIndex"]]["id"] == result["ruleId"]
        assert result["level"] in levels
        assert result["level"] == ("note" if issue.severity == "info" else issue.severity)
        assert result["message"]["text"] == issue.message
        fingerprints.add(result["partialFingerprints"]["primaryLocationLineHash"])
        physical = result["locations"][0]["physicalLocation"]
        artifact = physical["artifactLocation"]
        assert artifact["uriBaseId"] == "%SRCROOT%"
        uri = artifact["uri"]
        assert not PureWindowsPath(uri).drive and not uri.startswith("/") and "\\" not in uri
        assert uri == (prefix.rstrip("/") + "/" if prefix else "") + path
        if issue.location and issue.location.line:
            assert physical["region"]["startLine"] == issue.location.line >= 1
        else:
            assert "region" not in physical
    assert len(fingerprints) == 4


def test_sarif_schema(report: AuditReport) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(Path(__file__).with_name("sarif-minimal.json").read_text(encoding="utf-8"))
    jsonschema.validate(render_sarif(report), schema)


def test_windows_paper_root(report: AuditReport) -> None:
    report.paper_root = r"C:\papers\example"
    report.main_file = r"c:\papers\example\main.tex"
    result = render_sarif(report, uri_prefix="paper/")["runs"][0]["results"][-1]
    physical = result["locations"][0]["physicalLocation"]
    assert physical["artifactLocation"]["uri"] == "paper/main.tex"
