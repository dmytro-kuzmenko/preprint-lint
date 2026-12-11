"""Citation extraction and local consistency checks."""

from collections.abc import Sequence

from ..schemas import BibEntry, Citation, CitationIssue
from ..texsource import PaperSource, iter_commands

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


def is_preprint(entry: BibEntry) -> bool:
    fields = entry.fields
    return (
        entry.entry_type == "misc"
        or "arxiv" in fields.get("journal", "").casefold()
        or (
            not (fields.get("journal") or fields.get("booktitle"))
            and fields.get("archiveprefix", "").casefold() == "arxiv"
        )
    )


def local_checks(
    entries: Sequence[BibEntry], citations: Sequence[Citation]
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
        preprint = is_preprint(entry)
        if not fields.get("doi", "").strip() and (
            (preprint and not fields.get("eprint"))
            or (not preprint and entry.entry_type in {"article", "inproceedings"})
        ):
            issues.append(
                CitationIssue(
                    kind="missing_doi",
                    severity="info" if preprint else "warning",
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
