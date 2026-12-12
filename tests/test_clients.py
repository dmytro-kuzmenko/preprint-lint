import asyncio

import httpx

from preprint_lint.bib.clients import (
    CrossrefClient,
    DiskCache,
    RateLimiter,
    SemanticScholarClient,
)


async def test_rate_limit():
    now = 0

    async def sleep(seconds):
        nonlocal now
        now += seconds

    limiter = RateLimiter(3, lambda: now, sleep)
    await asyncio.gather(*(limiter.wait() for _ in range(3)))
    assert now == 6


async def test_retry_cache(tmp_path, http_data, monkeypatch):
    monkeypatch.setattr("preprint_lint.bib.clients.random.uniform", lambda a, b: 0.125)
    delays = []
    calls = []

    async def sleep(seconds):
        delays.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)

    def respond(request):
        calls.append(request)
        assert (
            request.headers["user-agent"]
            == "preprint-lint/0.1.1 (mailto:unknown@example.com)"
        )
        assert request.url.params["query.bibliographic"] == "ImageNet"
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "4"})
        if len(calls) == 2:
            raise httpx.ReadTimeout("timeout")
        if len(calls) == 3:
            return httpx.Response(503)
        return httpx.Response(200, content=(http_data / "crossref.json").read_bytes())

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:

        async def lookup(ttl=100):
            return await CrossrefClient(
                http, cache=DiskCache(tmp_path, ttl), min_interval=0, retries=3
            ).search("ImageNet")

        first = await lookup()
        assert first[0].authors == ["Jia Deng"] and first[0].year == 2009
        assert first == await lookup() and len(calls) == 4
        assert delays[0] == 4 and 1 <= delays[1] <= 1.25 and 2 <= delays[2] <= 2.25
        assert first == await lookup(0) and len(calls) == 5


async def test_metadata(mock_clients, tmp_path, http_data, monkeypatch):
    record = await mock_clients.arxiv.by_id("1706.03762")
    assert record.year == 2017 and record.authors == ["Ashish Vaswani"]
    monkeypatch.setenv("S2_API_KEY", "test")

    def respond(request):
        assert request.headers["x-api-key"] == "test"
        return httpx.Response(200, content=(http_data / "s2.json").read_bytes())

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        s2 = SemanticScholarClient(http, min_interval=0, cache=DiskCache(tmp_path))
        assert (await s2.search("features"))[0].arxiv_id == "0901.0001"


async def test_retry_budget(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock

    import pytest

    sleep = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", sleep)
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "12"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        client = SemanticScholarClient(http, min_interval=0, cache=DiskCache(tmp_path))
        with pytest.raises(httpx.TimeoutException):
            await client.search("test")
    sleep.assert_awaited_once_with(12)
    assert len(calls) == 2


async def test_scholar_arxiv(tmp_path, monkeypatch):
    monkeypatch.setenv("S2_API_KEY", "secret")

    def respond(request):
        assert request.headers["x-api-key"] == "secret"
        assert request.url.path == "/graph/v1/paper/arXiv:1234.56789"
        return httpx.Response(200, json={
            "title": "Test", "year": 2021, "venue": "",
            "publicationVenue": {"name": "CoRL"},
            "externalIds": {"DOI": "10.1234/example"},
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        client = SemanticScholarClient(http, cache=DiskCache(tmp_path))
        record = await client.by_arxiv("1234.56789")
    assert record.venue == "CoRL" and record.doi == "10.1234/example"
