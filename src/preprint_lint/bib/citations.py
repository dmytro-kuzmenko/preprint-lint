"""Citation extraction and local consistency checks."""

import re
from collections.abc import Sequence

from ..schemas import BibEntry, Citation, CitationIssue
from ..texsource import PaperSource, iter_commands
from .lookup import arxiv_id

COMMANDS = frozenset(
    [
        "cite",
        "citep",
        "citet",
        "citeauthor",
        "citealp",
        "citealt",
        "citeyear",
        "parencite",
        "textcite",
        "autocite",
        "nocite",
    ]
)


def extract_citations(paper: PaperSource) -> list[Citation]:
    return [
        Citation(key=key, command=name, location=file.location(offset))
        for file in paper.files
        for name, _, arg, offset in iter_commands(file.stripped_text, COMMANDS)
        for key in map(str.strip, arg.split(","))
        if key
    ]


def used_keys(entries: Sequence[BibEntry], citations: Sequence[Citation]) -> set[str]:
    if any(c.command == "nocite" and c.key == "*" for c in citations):
        return {e.key for e in entries}
    return {c.key for c in citations}


def local_checks(
    entries: Sequence[BibEntry], citations: Sequence[Citation], *, strict_doi: bool = False
) -> list[CitationIssue]:
    used = used_keys(entries, citations)
    seen: set[str] = set()
    issues = []
    for entry in entries:
        key, fields = entry.key, entry.fields
        if key in seen:
            issues.append(
                CitationIssue(
                    kind="duplicate_bib_key",
                    severity="error",
                    key=key,
                    location=entry.location,
                    message=f"Duplicate bibliography key {key}",
                )
            )
            continue
        seen.add(key)
        if key not in used:
            issues.append(
                CitationIssue(
                    kind="unused_bib_entry",
                    severity="warning",
                    key=key,
                    location=entry.location,
                    message=f"{key} is never cited",
                )
            )
        kind = entry.entry_type.casefold()
        suppressed = (
            kind not in {"article", "inproceedings", "incollection"}
            or arxiv_id(entry)
            or "arxiv" in fields.get("journal", "").casefold()
            or re.search(r"\bmodel[ -]?card\b", entry.title, re.I)
        )
        if not fields.get("doi", "").strip() and (strict_doi or not suppressed):
            issues.append(
                CitationIssue(
                    kind="missing_doi",
                    severity="warning" if strict_doi or kind == "article" else "info",
                    key=key,
                    location=entry.location,
                    message=f"No DOI for {key}",
                )
            )
    for citation in citations:
        if citation.key not in seen and not (
            citation.command == "nocite" and citation.key == "*"
        ):
            issues.append(
                CitationIssue(
                    kind="undefined_citation",
                    severity="error",
                    key=citation.key,
                    location=citation.location,
                    message=f"No entry for {citation.key}",
                )
            )
    return issues
