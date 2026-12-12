"""Structured paper audits over MCP stdio."""

import asyncio
import socket
from pathlib import Path

from anyio.to_thread import run_sync
from mcp.server import MCPServer
from pydantic import BaseModel

from .audit import Format, resolve_paper, run_full_audit, write_report
from .bib.verifier import SOURCES
from .report import render
from .schemas import AuditReport, AuditSummary, CitationIssue, RefIssue, TableMatch, TableMismatch

server = MCPServer("preprint-lint")


class Findings(BaseModel):
    table_matches: list[TableMatch]
    issues: list[CitationIssue | TableMismatch | RefIssue]
    summary: AuditSummary


class RenderedReport(BaseModel):
    format: Format
    content: str
    summary: AuditSummary
    output_path: str | None


def _findings(report: AuditReport) -> Findings:
    return Findings(table_matches=report.table_matches, issues=report.all_issues(), summary=report.summary)


@server.tool()
async def audit_bibtex(paper_path: str, main_tex: str | None = None, offline: bool = True,
                       sources: list[str] | None = None, strict_doi: bool = False) -> Findings:
    """Check citations and BibTeX entries, optionally querying metadata services."""
    def run() -> Findings:
        root, main = resolve_paper(paper_path, main_tex)
        return _findings(run_full_audit(root, main, strict_doi=strict_doi, offline=offline, checks=("bib",),
                                        sources=SOURCES if sources is None else sources))
    return await run_sync(run)


@server.tool()
async def audit_tables_vs_logs(paper_path: str, main_tex: str | None = None,
                               log_paths: list[str] | None = None,
                               rounding_tolerance: float = 1.0) -> Findings:
    """Check numeric claims and highlighting against local experiment logs."""
    def run() -> Findings:
        root, main = resolve_paper(paper_path, main_tex)
        return _findings(run_full_audit(root, main, offline=True, checks=("tables",),
                                        logs=log_paths, rounding_tolerance=rounding_tolerance))
    return await run_sync(run)


@server.tool()
async def audit_latex_refs(paper_path: str, main_tex: str | None = None) -> Findings:
    """Check LaTeX references, notation and assets."""
    def run() -> Findings:
        root, main = resolve_paper(paper_path, main_tex)
        return _findings(run_full_audit(root, main, offline=True, checks=("refs",)))
    return await run_sync(run)


@server.tool()
async def generate_audit_report(
    paper_path: str, main_tex: str | None = None, format: Format = "markdown",
    offline: bool = True, log_paths: list[str] | None = None, output_path: str | None = None,
    strict_doi: bool = False,
) -> RenderedReport:
    """Render a full report and optionally save it to an explicit path."""
    def run() -> RenderedReport:
        root, main = resolve_paper(paper_path, main_tex)
        report = run_full_audit(root, main, strict_doi=strict_doi, offline=offline, logs=log_paths)
        content = render(report, format)
        if output_path is not None:
            write_report(Path(output_path), content, report, root)
        return RenderedReport(format=format, content=content, summary=report.summary,
                              output_path=output_path)
    return await run_sync(run)


async def _serve() -> None:
    # Some sandboxes allow socketpair creation but deny asyncio's thread wakeups.
    reader, writer = socket.socketpair()
    with reader, writer:
        try:
            writer.send(b"x")
        except PermissionError:
            loop = asyncio.get_running_loop()

            def tick() -> None:
                loop.call_later(0.05, tick)

            tick()
    await server.run_stdio_async()


def main() -> None:
    asyncio.run(_serve())


if __name__ == "__main__":
    main()
