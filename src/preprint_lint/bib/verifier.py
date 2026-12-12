"""Combine local bibliography checks with bounded asynchronous lookups."""

import asyncio
import os
from collections.abc import Collection, Sequence
from pathlib import Path

import httpx

from ..schemas import BibEntry, Citation, CitationIssue, PaperMetadata
from ..texsource import load_paper
from .citations import extract_citations, local_checks, used_keys
from .clients import ArxivClient, CrossrefClient, DblpClient, DiskCache, OpenAlexClient, SemanticScholarClient
from .lookup import SOURCES, Clients, SourceState, lookup, similarity, submission
from .parser import load_bibliography
from .venues import normalize_venue


def _compare(
    entry: BibEntry, match: PaperMetadata | None, identity: PaperMetadata
) -> list[CitationIssue]:
    fields = entry.fields
    venue = "booktitle" if "booktitle" in fields else "journal"
    issues = []
    for field, expected, kind in (
        ("year", match.year if match else None, "year_mismatch"),
        (venue, match.venue if match else None, "venue_mismatch"),
        ("title", identity.title, "title_mismatch"),
    ):
        found = fields.get(field)
        if not found or not expected or found == str(expected):
            continue
        severity = "warning"
        if field == "title" and similarity(found, str(expected)) >= 0.9:
            continue
        if match and field == venue and (
            normalize_venue(found) == normalize_venue(str(expected))
            or "arxiv" in found.lower()
            or (submission(match) and match.source != "arxiv")
        ):
            continue
        if (
            field == "year"
            and found.isdecimal()
            and match and submission(match)
            and abs(int(found) - int(expected)) == 1
        ):
            severity = "info"
        location = entry.location.model_copy(
            update={"line": entry.field_lines.get(field, entry.line)}
        )
        issues.append(
            CitationIssue(
                kind=kind,
                severity=severity,
                key=entry.key,
                location=location,
                source=identity.source if field == "title" or not match else match.source,
                expected=str(expected),
                found=found,
                message=f"{field} for {entry.key} is {found}, expected {expected}",
            )
        )
    return issues


async def verify_bibliography(
    entries: Sequence[BibEntry],
    citations: Sequence[Citation],
    *,
    offline: bool,
    clients: Clients | None = None,
    concurrency: int = 4,
    sources: Collection[str] = SOURCES,
    disabled_sources: set[str] | None = None,
    strict_doi: bool = False,
) -> list[CitationIssue]:
    if unknown := set(sources) - SOURCES:
        raise ValueError(f"Unknown sources: {sorted(unknown)}")
    if not offline and clients is None:
        return await _with_session(entries, citations, None, concurrency, sources, disabled_sources, strict_doi)
    issues = local_checks(entries, citations, strict_doi=strict_doi)
    if offline or clients is None:
        return issues
    if concurrency < 1:
        raise ValueError("concurrency must be positive")
    state = SourceState()
    limit = asyncio.Semaphore(concurrency)
    missing = {i.key: i for i in issues if i.kind == "missing_doi"}

    async def verify(entry: BibEntry) -> list[CitationIssue]:
        async with limit:
            result = await lookup(entry, clients, sources, state)
        if entry.key in missing and result.doi_record:
            issue = missing[entry.key]
            issue.suggestion = issue.expected = result.doi_record.doi
            issue.source = result.doi_record.source

        results = _compare(entry, result.match, result.identity) if result.identity else []
        if result.match:
            return results
        errors = ", ".join(f"{k} ({v})" for k, v in sorted(result.failed.items()))
        if result.answered and not errors:
            results.append(CitationIssue(
                kind="unmatched_entry", severity="error", key=entry.key,
                location=entry.location, message=f"No match for {entry.key}",
            ))
        elif result.answered:
            answered = ", ".join(sorted(result.answered))
            results.append(CitationIssue(
                kind="lookup_failed", severity="warning", key=entry.key,
                location=entry.location,
                message=(f"Unverified: no match for {entry.key} at {answered}; "
                         f"lookup failed at {errors}"),
            ))
        else:
            errors = errors or "no applicable source selected"
            results.append(CitationIssue(
                kind="lookup_failed", severity="info", key=entry.key,
                location=entry.location, message=f"Lookup failed at {errors}",
            ))
        return results

    used = used_keys(entries, citations)
    unique: dict[str, BibEntry] = {}
    for entry in entries:
        if entry.key in used:
            unique.setdefault(entry.key, entry)
    for results in await asyncio.gather(*(verify(e) for e in unique.values())):
        issues.extend(results)
    if disabled_sources is not None:
        disabled_sources.update(state.disabled)
    return issues


async def _with_session(
    entries: Sequence[BibEntry],
    citations: Sequence[Citation],
    cache_dir: Path | None,
    concurrency: int,
    sources: Collection[str],
    disabled_sources: set[str] | None,
    strict_doi: bool,
) -> list[CitationIssue]:
    cache = DiskCache(cache_dir)
    async with httpx.AsyncClient(timeout=15) as session:
        clients = Clients(
            CrossrefClient(session, cache=cache),
            ArxivClient(session, cache=cache),
            SemanticScholarClient(session, cache=cache),
            DblpClient(session, cache=cache),
            OpenAlexClient(
                session, cache=cache, mailto=os.environ.get("OPENALEX_MAILTO"),
                api_key=os.environ.get("OPENALEX_API_KEY"),
            ),
        )
        return await verify_bibliography(
            entries, citations, offline=False, clients=clients, concurrency=concurrency,
            sources=sources, strict_doi=strict_doi, disabled_sources=disabled_sources,
        )


def run_bib_audit(
    paper_root: Path,
    main_tex: Path,
    offline: bool,
    cache_dir: Path | None = None,
    clients: Clients | None = None,
    sources: Collection[str] = SOURCES,
    disabled_sources: set[str] | None = None,
    strict_doi: bool = False,
) -> list[CitationIssue]:
    paper = load_paper(main_tex, paper_root)
    entries, citations = load_bibliography(paper), extract_citations(paper)
    if unknown := set(sources) - SOURCES:
        raise ValueError(f"Unknown sources: {sorted(unknown)}")
    if not offline and clients is None:
        return asyncio.run(_with_session(entries, citations, cache_dir, 4, sources, disabled_sources, strict_doi))
    return asyncio.run(
        verify_bibliography(entries, citations, offline=offline, clients=clients, sources=sources,
                            strict_doi=strict_doi, disabled_sources=disabled_sources)
    )
