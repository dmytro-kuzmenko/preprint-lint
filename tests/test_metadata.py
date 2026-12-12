"""Offline publication lookup and DOI policy regressions."""
import socket
from unittest.mock import AsyncMock

import httpx
import pytest

from preprint_lint.bib.citations import local_checks
from preprint_lint.bib.clients import DiskCache, OpenAlexClient
from preprint_lint.bib.verifier import verify_bibliography
from preprint_lint.schemas import BibEntry, Citation, SourceLocation

LOC = SourceLocation(file="memory")
CITE = Citation(key="x", command="cite", location=LOC)


def entry(kind="article", **fields):
    return BibEntry(key="x", entry_type=kind, fields=fields, location=LOC)


@pytest.mark.parametrize("fields, identifier", [
    ({"journal": "arXiv preprint arXiv:2501.12345v2"}, "2501.12345v2"),
    ({"note": "Available at arXiv:2501.12345."}, "2501.12345"),
    ({"howpublished": "arXiv:cs/0501001"}, "cs/0501001"),
    ({"publisher": "arXiv:2501.12345"}, "2501.12345"),
    ({"booktitle": "cs/0501001"}, "cs/0501001"),
    ({"eprint": "cs/0501001", "archivePrefix": "arXiv"}, "cs/0501001"),
    ({"eprint": "2501.12345", "eprinttype": "arxiv"}, "2501.12345"),
    ({"doi": "10.48550/arXiv.2501.12345"}, "2501.12345"),
    ({"url": "https://arxiv.org/pdf/cs/0501001.pdf"}, "cs/0501001"),
])
async def test_identifier_queries(mock_clients, fields, identifier):
    mock_clients.arxiv.by_id = AsyncMock(return_value=None)
    issues = await verify_bibliography([entry(**fields)], [CITE], clients=mock_clients,
                                       offline=False, sources={"arxiv"})
    mock_clients.arxiv.by_id.assert_awaited_once_with(identifier)
    assert [i.kind for i in issues] == ["unmatched_entry"]


@pytest.mark.parametrize("kind,severity", [
    ("article", "warning"), ("inproceedings", "info"), ("incollection", "info"),
    ("techreport", None), ("online", None), ("manual", None), ("software", None),
    ("model-card", None), ("misc", None),
])
def test_doi_policy(kind, severity):
    item = entry(kind)
    assert [i.severity for i in local_checks([item], [CITE])] == ([severity] if severity else [])
    strict, = local_checks([item], [CITE], strict_doi=True)
    assert strict.kind == "missing_doi" and strict.severity == "warning"


@pytest.mark.parametrize("status,body,content_type,reason", [
    (202, '{"results":[]}', "application/json", "202"),
    (429, "", "text/plain", "429"),
    (503, "", "text/plain", "503"),
    (200, '{"results":[]}', "text/html", "HTML"),
    (200, '{"results":[],"info":"cf-chl"}', "application/json", "challenge"),
])
async def test_failed_response(mock_clients, status, body, content_type, reason):
    def respond(request):
        return httpx.Response(status, text=body, headers={"Content-Type": content_type})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as session:
        client = mock_clients.openalex
        client.client, client.retries = session, 0
        issues = await verify_bibliography([entry("misc", title="Example")], [CITE],
                                           offline=False, clients=mock_clients, sources={"openalex"})
        issue, = issues
        assert issue.kind == "lookup_failed"
        assert "openalex" in issue.message and reason in issue.message


async def test_no_applicable_lookup(mock_clients):
    issue, = await verify_bibliography([entry("misc")], [CITE], offline=False,
                                       clients=mock_clients, sources={"arxiv"})
    assert issue.kind == "lookup_failed"


async def test_openalex_search(mock_clients):
    item = entry(title="Simulated Motion", year="2022", author="Lee, Jane", journal="Other")
    issues = await verify_bibliography([item], [CITE], offline=False,
                                       clients=mock_clients, sources={"openalex"})
    assert {i.kind: i.expected for i in issues} == {
        "year_mismatch": "2023", "venue_mismatch": "Example Journal",
        "missing_doi": "10.1234/motion",
    }
    assert all(i.source == "openalex" for i in issues)


async def test_openalex_direct(tmp_path):
    paths = []

    def respond(request):
        assert request.url.params["mailto"] == "user@example.org"
        paths.append(request.url.path)
        return httpx.Response(200, json={"title": "Motion"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as session:
        client = OpenAlexClient(session, mailto="user@example.org",
                                min_interval=0, cache=DiskCache(tmp_path))
        for _ in range(2):
            assert (await client.by_arxiv("2501.12345")).title == "Motion"
            assert (await client.by_doi("10.1234/example")).source == "openalex"
    assert paths == ["/works/doi:10.48550/arXiv.2501.12345", "/works/doi:10.1234/example"]



async def test_openalex_api_key_not_cached(tmp_path):
    seen = []

    def respond(request):
        seen.append(request.url.params.get("api_key"))
        return httpx.Response(200, json={"title": "Motion"})

    cache = DiskCache(tmp_path)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as session:
        client = OpenAlexClient(session, api_key="secret", min_interval=0, cache=cache)
        assert (await client.by_doi("10.1234/example")).title == "Motion"
        again = OpenAlexClient(session, api_key="other", min_interval=0, cache=cache)
        assert (await again.by_doi("10.1234/example")).title == "Motion"
    assert seen == ["secret"]
    assert cache.get("v3:https://api.openalex.org/works/doi:10.1234/example") is not None

def test_socket_guard():
    from types import SimpleNamespace

    sock = SimpleNamespace(family=socket.AF_INET)
    for connect in (socket.socket.connect, socket.socket.connect_ex):
        with pytest.raises(pytest.fail.Exception, match="Real socket"):
            connect(sock, ("192.0.2.1", 443))
    left, right = socket.socketpair()
    with left, right:
        assert left.fileno() >= 0 and right.fileno() >= 0
