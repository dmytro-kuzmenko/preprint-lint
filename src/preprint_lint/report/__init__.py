"""Render audit reports without writing files."""

from typing import Literal

from ..schemas import AuditReport
from .html import render_html
from .jsonout import render_json
from .markdown import render_markdown
from .sarif import render_sarif, to_json

__all__ = ["render", "render_markdown", "render_html", "render_sarif", "to_json", "render_json"]


def render(report: AuditReport, fmt: Literal["markdown", "html", "sarif", "json"]) -> str:
    """Serialize a report in the requested format."""
    return {"markdown": render_markdown, "html": render_html,
            "sarif": to_json, "json": render_json}[fmt](report)
