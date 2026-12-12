"""Async metadata clients. The caller owns the injected HTTP session."""

import asyncio
import os
import random
import time
from collections.abc import Awaitable, Callable
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote
from xml.etree import ElementTree as ET

import httpx

from .. import __version__
from ..schemas import PaperMetadata
from .cache import DiskCache

USER_AGENT = f"preprint-lint/{__version__} (mailto:unknown@example.com)"


class RateLimiter:
    def __init__(
        self,
        interval: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.interval, self.clock, self.sleep = interval, clock, sleep
        self.ready = 0.0
        self.lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self.lock:
            delay = self.ready - self.clock()
            if delay > 0:
                await self.sleep(delay)
            self.ready = self.clock() + self.interval


def _retry_after(value: str) -> float:
    try:
        return float(value)
    except ValueError:
        try:
            return parsedate_to_datetime(value).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            return 0


class _Client:
    interval: float
    base: str

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        cache: DiskCache | None = None,
        min_interval: float | None = None,
        retries: int = 2,
        user_agent: str = USER_AGENT,
    ):
        self.client = client
        self.cache = cache or DiskCache()
        self.headers = {"User-Agent": user_agent}
        self.limiter = RateLimiter(
            self.interval if min_interval is None else min_interval
        )
        self.retries = retries

    async def _fetch(
        self,
        path: str,
        params: dict[str, str],
        parse: Callable[[httpx.Response], list[PaperMetadata]],
    ) -> list[PaperMetadata]:
        url = httpx.URL(self.base + path, params=params or None)
        key = "v3:" + str(url.copy_remove_param("api_key"))
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        remaining = 20.0
        for attempt in range(self.retries + 1):
            await self.limiter.wait()
            retry = 0.0
            status = None
            try:
                response = await self.client.get(url, headers=self.headers)
            except httpx.TimeoutException:
                if attempt == self.retries:
                    raise
            else:
                status = response.status_code
                body = response.text.casefold()
                challenge = "text/html" in response.headers.get("content-type", "").lower() or any(
                    marker in body for marker in ("making sure you're not a bot", "captcha",
                                                  "just a moment", "cf-chl", "<html")
                )
                if status == 202 or (challenge and status != 429 and status < 500):
                    raise ValueError(f"HTTP {status} incomplete response or HTML challenge")
                if status == 404:
                    return []
                if attempt == self.retries or not (
                    response.status_code == 429 or response.is_server_error
                ):
                    response.raise_for_status()
                    values = parse(response)
                    self.cache.put(key, values)
                    return values
                retry = _retry_after(response.headers.get("Retry-After", ""))
            delay = max(0.5 * 2**attempt + random.uniform(0, 0.25), retry)
            if delay > remaining:
                # Respect long Retry-After values by abandoning this request.
                reason = f"HTTP {status} " if status else ""
                raise httpx.TimeoutException(reason + "retry budget exceeded")
            remaining -= delay
            await asyncio.sleep(delay)
        raise ValueError("retries must be nonnegative")


def _crossref(item: dict[str, Any]) -> PaperMetadata:
    year = next(
        (
            item[k]["date-parts"][0][0]
            for k in ("published", "issued", "published-print", "published-online")
            if item.get(k, {}).get("date-parts")
        ),
        None,
    )
    return PaperMetadata(
        source="crossref",
        work_type=item.get("type"),
        title=item["title"][0],
        year=year,
        authors=[
            a.get("name") or f"{a.get('given', '')} {a.get('family', '')}".strip()
            for a in item.get("author", [])
        ],
        venue=(item.get("container-title") or [None])[0],
        doi=item.get("DOI"),
        url=item.get("URL"),
    )


class CrossrefClient(_Client):
    base = "https://api.crossref.org/works"
    interval = 0.2

    async def by_doi(self, doi: str) -> PaperMetadata | None:
        records = await self._fetch(
            "/" + quote(doi, safe="/"), {}, lambda r: [_crossref(r.json()["message"])]
        )
        return next(iter(records), None)

    async def search(self, title: str) -> list[PaperMetadata]:
        return await self._fetch(
            "",
            {"query.bibliographic": title, "rows": "5"},
            lambda r: [
                _crossref(i) for i in r.json()["message"]["items"] if i.get("title")
            ],
        )


def _atom(response: httpx.Response) -> list[PaperMetadata]:
    records = []
    root = ET.fromstring(response.content)
    if root.tag.split("}")[-1] != "feed":
        raise ValueError("Expected an Atom feed")
    for node in root.findall("{*}entry"):
        url = node.findtext("{*}id", "")
        if url.endswith("/api/errors"):
            raise ValueError("arXiv API error")
        year = node.findtext("{*}published", "")[:4]
        records.append(
            PaperMetadata(
                source="arxiv",
                title=" ".join(node.findtext("{*}title", "").split()),
                authors=[a.text or "" for a in node.findall("{*}author/{*}name")],
                venue=node.findtext("{*}journal_ref"),
                doi=node.findtext("{*}doi"),
                year=int(year) if year else None,
                url=url,
                arxiv_id=url.split("/abs/")[-1],
            )
        )
    return records


class ArxivClient(_Client):
    base = "https://export.arxiv.org/api/query"
    interval = 3

    async def by_id(self, arxiv_id: str) -> PaperMetadata | None:
        return next(iter(await self._fetch("", {"id_list": arxiv_id}, _atom)), None)


def _scholar(response: httpx.Response) -> list[PaperMetadata]:
    records = []
    data = response.json()
    for item in data["data"] if "data" in data else [data]:
        ids = item.get("externalIds") or {}
        records.append(
            PaperMetadata(
                source="semantic_scholar",
                title=item["title"],
                authors=[a["name"] for a in item.get("authors", [])],
                year=item.get("year"),
                venue=(item.get("publicationVenue") or {}).get("name") or item.get("venue"),
                url=item.get("url"),
                doi=ids.get("DOI"),
                arxiv_id=ids.get("ArXiv"),
            )
        )
    return records


class SemanticScholarClient(_Client):
    base = "https://api.semanticscholar.org/graph/v1/paper"
    interval = 1

    def __init__(
        self, client: httpx.AsyncClient, *, api_key: str | None = None, **kwargs: Any
    ):
        super().__init__(client, **kwargs)
        if key := api_key or os.getenv("S2_API_KEY"):
            self.headers["x-api-key"] = key

    async def by_arxiv(self, identifier: str) -> PaperMetadata | None:
        records = await self._fetch(
            "/arXiv:" + quote(identifier, safe=""),
            {"fields": "title,authors,year,venue,externalIds,publicationVenue"},
            _scholar,
        )
        return next(iter(records), None)

    async def search(self, title: str) -> list[PaperMetadata]:
        return await self._fetch(
            "/search",
            {
                "query": title,
                "limit": "5",
                "fields": "title,authors,year,venue,externalIds,url,publicationVenue",
            },
            _scholar,
        )


def _dblp(response: httpx.Response) -> list[PaperMetadata]:
    records = []
    for hit in response.json()["result"]["hits"].get("hit", []):
        info = hit["info"]
        authors = info.get("authors", {}).get("author", [])
        if isinstance(authors, dict):
            authors = [authors]
        records.append(PaperMetadata(
            source="dblp",
            title=info["title"],
            authors=[author["text"] for author in authors],
            year=info.get("year"),
            venue=info.get("venue"),
            doi=info.get("doi"),
            url=info.get("url"),
        ))
    return records


class DblpClient(_Client):
    base = "https://dblp.org/search/publ/api"
    interval = 1

    async def search(self, title: str) -> list[PaperMetadata]:
        return await self._fetch("", {"q": title, "format": "json", "h": "5"}, _dblp)


def _openalex(item: dict[str, Any]) -> PaperMetadata:
    source = (item.get("primary_location") or {}).get("source") or {}
    return PaperMetadata(
        source="openalex", title=item.get("title") or item["display_name"],
        authors=[a["author"]["display_name"] for a in item.get("authorships") or []
                 if (a.get("author") or {}).get("display_name")],
        year=item.get("publication_year"), venue=source.get("display_name"),
        doi=(item.get("doi") or "").removeprefix("https://doi.org/") or None,
        url=item.get("id"), work_type=item.get("type"),
    )


class OpenAlexClient(_Client):
    base = "https://api.openalex.org/works"
    interval = 0.2

    def __init__(
        self, client: httpx.AsyncClient, *, mailto: str | None = None,
        api_key: str | None = None, **kwargs: Any,
    ):
        super().__init__(client, **kwargs)
        self.params = {"mailto": mailto} if mailto else {}
        if api_key:
            self.params["api_key"] = api_key

    async def by_doi(self, doi: str) -> PaperMetadata | None:
        records = await self._fetch(
            "/doi:" + quote(doi, safe="/"), self.params, lambda r: [_openalex(r.json())]
        )
        return next(iter(records), None)

    async def by_arxiv(self, identifier: str) -> PaperMetadata | None:
        return await self.by_doi("10.48550/arXiv." + identifier)

    async def search(self, title: str) -> list[PaperMetadata]:
        return await self._fetch(
            "", {**self.params, "search": title, "per-page": "5"},
            lambda r: [_openalex(i) for i in r.json()["results"]],
        )
