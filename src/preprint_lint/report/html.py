"""Standalone, severity-sorted audit tables."""

from html import escape

from ..schemas import AuditReport
from .common import FOOTER, HEADERS, SUMMARY, groups, rows, summary

_STYLE = """
body{margin:4vw;font:16px/1.5 system-ui;color:#17233c;background:#f5f7fb}
section{display:flex;gap:1em;flex-wrap:wrap}
article,table{background:white;border:1px solid #dfe5ef;border-radius:10px}
article{padding:1em;flex:1}strong{display:block;font-size:1.2em}
div{overflow:auto}table{width:100%;border-spacing:0;font-size:.9em}
th,td{text-align:left;padding:.7em;border-bottom:1px solid #edf0f5;vertical-align:top}
td{overflow-wrap:anywhere}button{font:inherit;font-weight:bold;border:0;background:none;cursor:pointer}
span{padding:.2em .6em;border-radius:1em;font-weight:600;white-space:nowrap}
.error{color:#971b32;background:#ffe5ea}.warning{color:#764400;background:#fff0c7}
.info{color:#074789;background:#e1efff}footer{margin-top:2em}
"""
_SORT = """
document.querySelectorAll('th button').forEach(button => {
  button.onclick = () => {
    const th = button.parentElement, table = th.closest('table'), body = table.tBodies[0];
    const direction = th.getAttribute('aria-sort') === 'ascending' ? -1 : 1;
    table.querySelectorAll('th').forEach(h => h.removeAttribute('aria-sort'));
    th.setAttribute('aria-sort', direction === 1 ? 'ascending' : 'descending');
    const value = row => row.cells[th.cellIndex].textContent;
    const compare = (a,b) => value(a).localeCompare(value(b), 'en', {numeric:true});
    [...body.rows].sort((a,b) => direction * compare(a,b)).forEach(row => body.append(row));
  };
});
"""


def render_html(report: AuditReport) -> str:
    """Render standalone HTML with sortable tables."""
    title = escape(f"{report.tool_name} audit — {report.main_file}")
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             f"<title>{title}</title><style>{_STYLE}</style></head><body>",
             f"<h1>{title}</h1><h2>Summary</h2><section>"]
    for category, *counts in summary(report):
        totals = " · ".join(f"{n} {label}" for n, label in zip(counts, SUMMARY[1:]))
        parts.append(f"<article><strong>{category}</strong>{totals}</article>")
    parts.append("</section>")
    for category, _, issues in groups(report):
        parts.append(f"<h2>{category}</h2><div><table><thead><tr>")
        parts.extend(f"<th><button>{label} ↕</button></th>" for label in HEADERS)
        parts.append("</tr></thead><tbody>")
        for severity, *values in rows(issues):
            parts.append(f'<tr><td><span class="{severity}">{severity}</span></td>')
            parts.extend(f"<td>{escape(v)}</td>" for v in values)
            parts.append("</tr>")
        parts.append("</tbody></table></div>")
    parts.append(f"<footer>{FOOTER}</footer><script>{_SORT}</script></body></html>")
    return "\n".join(parts)
