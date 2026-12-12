"""SARIF 2.1.0 export."""

import hashlib
import json
from collections import Counter
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any
from urllib.parse import quote

from ..schemas import AuditReport, Severity
from .common import groups


def _uri(file: str, root: str, prefix: str) -> str:
    """Encode path components after removing any absolute paper root."""
    path = PurePosixPath(file.replace("\\", "/"))
    base = PurePosixPath(root.replace("\\", "/"))
    windows = PureWindowsPath(file)
    if windows.drive and windows.is_relative_to(PureWindowsPath(root)):
        path = PurePosixPath(windows.relative_to(PureWindowsPath(root)).as_posix())
    elif path.is_absolute() and path.is_relative_to(base):
        path = path.relative_to(base)
    parts = (*PurePosixPath(prefix.replace("\\", "/")).parts, *path.parts)
    return quote("/".join(p for p in parts if p not in {"/", "//", ".."} and not p.endswith(":")))


def render_sarif(report: AuditReport, uri_prefix: str = "") -> dict[str, Any]:
    """Map paper-relative findings to repository paths for code scanning."""
    rules: list[dict[str, Any]] = []
    indices: dict[str, int] = {}
    results = []
    occurrences: Counter[str] = Counter()
    for category, code, issues in groups(report):
        for issue in issues:
            rule = f"PPL-{code}-{issue.kind}"
            level = "note" if issue.severity == Severity.info else str(issue.severity)
            if rule not in indices:
                indices[rule] = len(rules)
                rules.append({
                    "id": rule,
                    "name": "".join(word.title() for word in issue.kind.split("_")),
                    "properties": {"tags": [category.lower()]},
                    "shortDescription": {"text": issue.kind.replace("_", " ").capitalize()},
                    "defaultConfiguration": {"level": level},
                })
            loc = issue.location
            uri = _uri(loc.file if loc else report.main_file, report.paper_root, uri_prefix)
            physical: dict[str, Any] = {"artifactLocation": {"uri": uri, "uriBaseId": "%SRCROOT%"}}
            if loc and loc.line:
                physical["region"] = {"startLine": loc.line}
            anchor = loc.snippet.strip() if loc and loc.snippet else issue.message
            digest = hashlib.sha256(f"{rule}\0{uri}\0{anchor}".encode()).hexdigest()
            occurrences[digest] += 1
            results.append({
                "ruleId": rule, "ruleIndex": indices[rule], "level": level,
                "message": {"text": issue.message},
                "locations": [{"physicalLocation": physical}],
                "partialFingerprints": {"primaryLocationLineHash": f"{digest[:16]}:{occurrences[digest]}"},
            })
    driver = {"name": report.tool_name, "version": report.tool_version,
              "informationUri": "https://pypi.org/project/preprint-lint/", "rules": rules}
    return {"$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0",
            "runs": [{"tool": {"driver": driver},
                      "originalUriBaseIds": {"%SRCROOT%": {"uri": "file:///"}},
                      "results": results}]}


def to_json(report: AuditReport, uri_prefix: str = "") -> str:
    """Serialize the SARIF document as JSON."""
    return json.dumps(render_sarif(report, uri_prefix), indent=2, ensure_ascii=False)
