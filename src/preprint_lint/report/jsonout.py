"""Native report serialization."""

from ..schemas import AuditReport


def render_json(report: AuditReport) -> str:
    """Render the native report as JSON."""
    return report.model_dump_json(indent=2)
