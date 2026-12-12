"""Exercise the installed SDK over a real stdio connection."""

import sys

from mcp.client import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from preprint_lint.schemas import AuditReport


async def test_stdio(sample_paper_dir, tmp_path):
    params = StdioServerParameters(command=sys.executable, args=["-m", "preprint_lint.mcp_server"])
    checks = {
        "audit_bibtex": {"undefined_citation", "unused_bib_entry", "missing_doi"},
        "audit_tables_vs_logs": {"value_mismatch", "bold_not_best", "rounding_drift",
                                 "prose_claim_mismatch"},
        "audit_latex_refs": {"undefined_ref", "duplicate_label", "missing_asset",
                             "overleaf_hostile", "inconsistent_notation", "unused_label",
                             "float_not_referenced"},
    }
    args = {"paper_path": str(sample_paper_dir)}
    async with stdio_client(params) as streams, ClientSession(*streams, read_timeout_seconds=15) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        assert {t.name for t in tools} == {*checks, "generate_audit_report"}
        assert all(t.output_schema for t in tools)
        for name, kinds in checks.items():
            result = await client.call_tool(name, args)
            assert not result.is_error, result.content
            data = result.structured_content
            assert data["summary"]["offline"]
            assert data["summary"]["warnings" if name == "audit_tables_vs_logs" else "errors"] > 0
            assert {i["kind"] for i in data["issues"]} >= kinds
        strict = await client.call_tool("audit_bibtex", {**args, "strict_doi": True})
        assert sum(i["kind"] == "missing_doi" and i["severity"] == "warning"
                   for i in strict.structured_content["issues"]) == 8
        path = tmp_path / "report.json"
        result = await client.call_tool("generate_audit_report", {
            **args, "format": "json", "output_path": str(path),
        })
        assert not result.is_error, result.content
        data = result.structured_content
        assert data["format"] == "json" and data["output_path"] == str(path)
        assert data["content"] == path.read_text(encoding="utf-8")
        report = AuditReport.model_validate_json(data["content"])
        assert data["summary"] == report.summary.model_dump()
        assert report.summary.table_cells.checked == 6
        assert report.summary.offline and report.summary.errors == 4
        bad = await client.call_tool("generate_audit_report", {
            **args, "output_path": str(tmp_path / "paper.bib"),
        })
        assert bad.is_error and not (tmp_path / "paper.bib").exists()
