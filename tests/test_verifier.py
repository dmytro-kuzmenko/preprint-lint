from pathlib import Path
from unittest.mock import AsyncMock

import httpx

from preprint_lint.bib.verifier import run_bib_audit, verify_bibliography
from preprint_lint.schemas import BibEntry, Citation, PaperMetadata, Severity, SourceLocation


def test_online(sample_paper_dir, mock_clients):
    results = run_bib_audit(
        sample_paper_dir, Path("main.tex"), False, clients=mock_clients
    )
    assert all(isinstance(i.severity, Severity) and str(i.severity) == i.severity.value for i in results)
    issues = {(i.kind, i.key): i for i in results}
    year = issues["year_mismatch", "vaswani2017attention"]
    assert (year.found, year.expected, year.location.line) == ("2018", "2017", 4)
    venue = issues["venue_mismatch", "brohan2023rt2"]
    assert (venue.found, venue.expected, venue.location.line) == (
        "ICML",
        "CoRL",
        13,
    )
    assert year.severity == venue.severity == "warning"
    assert year.source == venue.source == "dblp"
    assert ("missing_doi", "vaswani2017attention") not in issues
    assert issues["missing_doi", "deng2009imagenet"].severity == "info"
    assert issues["unmatched_entry", "patel2025contact"].severity == "error"
    assert (
        issues["missing_doi", "deng2009imagenet"].suggestion
        == "10.1109/CVPR.2009.5206848"
    )
    assert sum(i.kind.endswith("_mismatch") for i in results) == 2
    assert not any(i.kind == "lookup_failed" for i in results)


def test_offline(sample_paper_dir):
    clients = AsyncMock()
    assert run_bib_audit(sample_paper_dir, Path("main.tex"), True, clients=clients)
    assert not clients.mock_calls


async def test_degraded_and_direct_match(mock_clients):
    loc = SourceLocation(file="file")
    entry = BibEntry(
        key="X",
        entry_type="article",
        fields={"title": "Test", "year": "2020", "eprint": "2301.12345"},
        location=loc,
    )
    cite = Citation(key="X", command="cite", location=loc)

    async def check():
        return await verify_bibliography(
            [entry], [cite], offline=False, clients=mock_clients
        )

    mock_clients.arxiv.by_id = AsyncMock(side_effect=httpx.ConnectError("offline"))
    partial = {i.kind: i for i in await check()}
    assert partial["lookup_failed"].severity == "warning"
    assert "arxiv" in partial["lookup_failed"].message
    assert "unmatched_entry" not in partial
    kinds = {i.kind for i in await verify_bibliography(
        [entry], [cite], offline=False, clients=mock_clients, sources={"arxiv"}
    )}
    assert "lookup_failed" in kinds and "unmatched_entry" not in kinds
    mock_clients.arxiv.by_id = AsyncMock(
        return_value=PaperMetadata(title="Another work", year=2019, source="arxiv")
    )
    issues = {i.kind: i for i in await check()}
    assert issues["title_mismatch"].severity == "warning"
    assert "year_mismatch" not in issues


async def test_arxiv_links_and_publication(mock_clients):
    loc = SourceLocation(file="file")
    cite = Citation(key="X", command="cite", location=loc)
    mock_clients.s2.by_arxiv = AsyncMock(return_value=PaperMetadata(
        title="Attention Is All You Need", year=2018, venue="ICML",
        source="semantic_scholar", doi="10.1234/published",
    ))
    mock_clients.dblp.search = AsyncMock()
    for name, value in (
        ("doi", "10.48550/arXiv.1706.03762"),
        ("url", "https://arxiv.org/pdf/1706.03762.pdf?download=1"),
    ):
        entry = BibEntry(
            key="X", entry_type="inproceedings", location=loc,
            fields={name: value, "title": "Wrong title", "booktitle": "ICML", "year": "2017"},
        )
        results = await verify_bibliography(
            [entry], [cite], offline=False, clients=mock_clients,
            sources={"arxiv", "semantic_scholar"},
        )
        issues = {i.kind: i for i in results}
        assert issues["title_mismatch"].source == "arxiv"
        assert "year_mismatch" not in issues
        mock_clients.s2.by_arxiv.assert_awaited_with("1706.03762")
        if name == "url":
            assert "missing_doi" not in issues
    mock_clients.dblp.search.assert_not_awaited()


def test_source_selection(sample_paper_dir, mock_clients):
    mock_clients.s2.by_arxiv = AsyncMock()
    mock_clients.s2.search = AsyncMock()
    results = run_bib_audit(
        sample_paper_dir, Path("main.tex"), False, clients=mock_clients,
        sources={"crossref", "arxiv", "dblp"},
    )
    mock_clients.s2.by_arxiv.assert_not_awaited()
    mock_clients.s2.search.assert_not_awaited()
    assert any(i.kind == "venue_mismatch" and i.source == "dblp" for i in results)


def test_cli_sources(monkeypatch, sample_paper_dir):
    from unittest.mock import Mock

    from typer.testing import CliRunner

    from preprint_lint.cli import app
    from preprint_lint.schemas import AuditReport

    def report_disabled(*args, **kwargs):
        kwargs["disabled_sources"].add("dblp")
        return []

    audit = Mock(side_effect=report_disabled)
    monkeypatch.setattr("preprint_lint.bib.verifier.run_bib_audit", audit)
    result = CliRunner().invoke(
        app, ["bib", str(sample_paper_dir), "--format", "json", "--sources", "arxiv,dblp"]
    )
    assert result.exit_code == 0
    assert AuditReport.model_validate_json(result.stdout).citation_issues == []
    assert "Disabled after repeated failures: dblp" in result.stderr
    assert audit.call_args.kwargs["sources"] == {"arxiv", "dblp"}


async def test_entry_timeout_preserves_other_sources(mock_clients, monkeypatch):
    import asyncio

    async def stalled(title):
        await asyncio.Event().wait()

    monkeypatch.setattr("preprint_lint.bib.lookup.ENTRY_TIMEOUT", 0)
    mock_clients.s2.search = stalled
    mock_clients.dblp.search = AsyncMock(return_value=[])
    loc = SourceLocation(file="file")
    entry = BibEntry(
        key="X", entry_type="misc", fields={"title": "Test"}, location=loc
    )
    issues = await verify_bibliography(
        [entry], [Citation(key="X", command="cite", location=loc)],
        clients=mock_clients, offline=False, sources={"dblp", "semantic_scholar"},
    )
    unverified = next(i for i in issues if i.kind == "lookup_failed")
    assert unverified.severity == "warning"
    assert "semantic_scholar" in unverified.message and "dblp" in unverified.message
    assert not any(i.kind == "unmatched_entry" for i in issues)


def _attention(key="A"):
    loc = SourceLocation(file="file")
    entry = BibEntry(
        key=key, entry_type="inproceedings", location=loc,
        fields={"title": "Attention Is All You Need", "year": "2018",
                "author": "Vaswani, Ashish and others", "booktitle": "NeurIPS"},
    )
    return entry, Citation(key=key, command="cite", location=loc)


async def test_crossref_collision_and_publication_priority(mock_clients):
    entry, cite = _attention()
    chapter = {
        "title": [entry.title], "type": "book-chapter",
        "DOI": "10.1007/978-3-031-84300-6_13",
        "issued": {"date-parts": [[2025]]}, "container-title": ["Springer"],
        "author": [{"family": "Vaswani"}],
    }
    items = [chapter]

    def respond(request):
        return httpx.Response(200, json={"message": {"items": items}})

    async def check():
        mock_clients.crossref.cache.get = lambda key: None
        return {i.kind: i for i in await verify_bibliography(
            [entry], [cite], offline=False, clients=mock_clients, sources={"crossref"}
        )}

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as session:
        mock_clients.crossref.client = session
        for year, author in [(2025, "Vaswani"), (2017, "Other")]:
            chapter.update(issued={"date-parts": [[year]]}, author=[{"family": author}])
            issues = await check()
            assert "unmatched_entry" in issues
            assert not {"year_mismatch", "venue_mismatch"} & issues.keys()
            assert issues["missing_doi"].suggestion is None

        chapter["author"] = [{"given": "Ashish", "family": "Vaswani"}]
        items.append(dict(chapter, type="proceedings-article", DOI="10.1234/valid"))
        for kind in ("book-chapter", "posted-content", "reference-entry"):
            chapter["type"] = kind
            assert (await check())["missing_doi"].suggestion == "10.1234/valid"


async def test_arxiv_year_and_identifier_preference(mock_clients):
    entry, cite = _attention()
    entry.fields.update(year="2022", eprint="1706.03762")
    hit = PaperMetadata(source="crossref", title=entry.title, year=2018, doi="10.1234/search")
    mock_clients.crossref.search = AsyncMock(return_value=[hit])
    mock_clients.s2.by_arxiv = AsyncMock(return_value=None)

    async def suggestion():
        issues = await verify_bibliography(
            [entry], [cite], offline=False, clients=mock_clients,
            sources={"arxiv", "crossref", "semantic_scholar"}, strict_doi=True,
        )
        return next(i.suggestion for i in issues if i.kind == "missing_doi")

    assert await suggestion() == hit.doi
    mock_clients.s2.by_arxiv.return_value = PaperMetadata(
        source="semantic_scholar", title=entry.title, doi="10.1234/direct"
    )
    assert await suggestion() == "10.1234/direct"


async def test_consolidated_failures_and_recovery(mock_clients):
    entry, cite = _attention()
    mock_clients.crossref.search = AsyncMock(side_effect=httpx.ConnectError("offline"))
    mock_clients.dblp.search = AsyncMock(side_effect=[
        httpx.ConnectError("offline"), [PaperMetadata(source="dblp", title=entry.title)]
    ])

    async def failures():
        issues = await verify_bibliography(
            [entry], [cite], offline=False, clients=mock_clients, sources={"crossref", "dblp"}
        )
        return [i for i in issues if i.kind == "lookup_failed"]

    issue, = await failures()
    assert issue.severity is Severity.info and "crossref (ConnectError), dblp (ConnectError)" in issue.message
    assert not await failures()


async def test_breakers_are_consecutive_and_per_run(mock_clients):
    from collections import Counter

    calls = Counter()

    def respond(request):
        host = request.url.host
        calls[host] += 1
        if host == "dblp.org":
            if calls[host] == 3:
                return httpx.Response(200, json={"result": {"hits": {}}})
            return httpx.Response(202, text="<html>Making sure you're not a bot!</html>")
        return httpx.Response(429, headers={"Retry-After": "100"})

    entries, citations = zip(*(_attention(str(i)) for i in range(9)))
    for i, entry in enumerate(entries):
        entry.fields["title"] += str(i)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as session:
        mock_clients.dblp.client = mock_clients.s2.client = session
        mock_clients.dblp.cache.get = lambda key: None
        for _ in range(2):
            calls.clear()
            disabled = set()
            issues = await verify_bibliography(
                entries, citations, offline=False, clients=mock_clients,
                sources={"dblp", "semantic_scholar"}, disabled_sources=disabled,
            )
            assert calls == {"dblp.org": 6, "api.semanticscholar.org": 3}
            assert disabled == {"dblp", "semantic_scholar"}
            assert sum(i.kind == "lookup_failed" for i in issues) == 9
            assert not any(i.kind == "unmatched_entry" for i in issues)
