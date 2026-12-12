"""Resolve identifiers and rank publication records."""

import asyncio
import re
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass, field
from functools import partial
from difflib import SequenceMatcher
from xml.etree.ElementTree import ParseError

import httpx

from ..schemas import BibEntry, PaperMetadata
from .clients import ArxivClient, CrossrefClient, DblpClient, OpenAlexClient, SemanticScholarClient
from .parser import normalize_title
from .venues import normalize_venue


@dataclass
class Clients:
    crossref: CrossrefClient
    arxiv: ArxivClient
    s2: SemanticScholarClient
    dblp: DblpClient
    openalex: OpenAlexClient | None = None


def similarity(a: str, b: str) -> float:
    x, y = normalize_title(a), normalize_title(b)
    if not x or not y:
        return 0
    left, right = set(x.split()), set(y.split())
    return max(
        SequenceMatcher(None, x, y, autojunk=False).ratio(),
        len(left & right) / len(left | right),
    )


_FAILURES = (
    httpx.HTTPError,
    OSError,
    ValueError,
    ParseError,
    KeyError,
    IndexError,
    TypeError,
    AttributeError,
)


ENTRY_TIMEOUT = 60.0
SOURCES = frozenset({"crossref", "arxiv", "dblp", "openalex", "semantic_scholar"})


_ID = r"(?:\d{4}\.\d{4,5}|[a-z][a-z.-]*/\d{7})(?:v\d+)?\b"


def arxiv_id(entry: BibEntry) -> str:
    fields = {k.casefold(): v.strip().replace("{", "").replace("}", "")
              for k, v in entry.fields.items()}
    for name in ("doi", "url", "eprint", "journal", "note", "howpublished", "booktitle", "publisher"):
        value = fields.get(name, "")
        match = re.search(
            rf"(?:10\.48550/arxiv\.|arxiv\.org/(?:abs|pdf|html)/|arxiv\s*:\s*)({_ID})",
            value, re.I,
        )
        if match:
            return match[1]
        if name == "eprint":
            prefix = fields.get("archiveprefix") or fields.get("eprinttype", "arxiv")
            if prefix.casefold() == "arxiv" and re.fullmatch(_ID, value, re.I):
                return value
        elif re.fullmatch(_ID, value, re.I) and "/" in value:
            return value
    return ""


def submission(record: PaperMetadata) -> bool:
    venue = normalize_venue(record.venue or "")
    return (
        record.source == "arxiv"
        or venue in {"corr", "arxiv"}
        or venue.startswith("arxiv ")
        or (not venue and bool(record.arxiv_id))
    )


def _surname(name: str) -> str:
    first = re.split(r"\s+and\s+", name, maxsplit=1, flags=re.I)[0]
    family = re.sub(r"\s+\d{4}$", "", first.split(",")[0].strip())
    words = normalize_title(family).split()
    return words[-1] if words and words != ["others"] else ""


def _matches(entry: BibEntry, record: PaperMetadata) -> bool:
    author = _surname(entry.fields.get("author", ""))
    other = _surname(record.authors[0]) if record.authors else ""
    return similarity(entry.title, record.title) >= 0.9 and (
        not author or not other or author == other
    )


@dataclass
class SourceState:
    disabled: set[str] = field(default_factory=set)
    failures: dict[str, int] = field(default_factory=dict)
    locks: dict[str, asyncio.Lock] = field(default_factory=dict)


@dataclass
class Lookup:
    deadline: float
    state: SourceState
    identity: PaperMetadata | None = None
    match: PaperMetadata | None = None
    doi_record: PaperMetadata | None = None
    answered: set[str] = field(default_factory=set)
    failed: dict[str, str] = field(default_factory=dict)

    async def query(
        self,
        source: str,
        request: Callable[[], Awaitable[list[PaperMetadata] | PaperMetadata | None]],
    ) -> list[PaperMetadata]:
        state = self.state
        lock = state.locks.setdefault(source, asyncio.Lock())
        try:
            async with asyncio.timeout_at(self.deadline):
                await lock.acquire()
        except TimeoutError:
            self.failed[source] = "timeout"
            return []
        try:
            if source in state.disabled:
                self.failed[source] = "circuit open"
                return []
            try:
                async with asyncio.timeout_at(min(self.deadline, asyncio.get_running_loop().time() + 30)):
                    result = await request()
            except _FAILURES as exc:
                if isinstance(exc, httpx.HTTPStatusError):
                    reason = f"HTTP {exc.response.status_code}"
                elif str(exc).startswith("HTTP "):
                    reason = str(exc)
                else:
                    reason = type(exc).__name__
                self.failed[source] = reason
                state.failures[source] = state.failures.get(source, 0) + 1
                if state.failures[source] >= 3:
                    state.disabled.add(source)
                return []
            state.failures[source] = 0
            self.answered.add(source)
            if isinstance(result, list):
                return result
            return [result] if result else []
        finally:
            lock.release()


async def lookup(
    entry: BibEntry, clients: Clients, sources: Collection[str], state: SourceState | None = None
) -> Lookup:
    result = Lookup(asyncio.get_running_loop().time() + ENTRY_TIMEOUT, state or SourceState())
    identifier = arxiv_id(entry)
    doi = entry.fields.get("doi", "").strip()
    direct: list[PaperMetadata] = []
    year = entry.fields.get("year", "").strip()
    years = {int(year)} if year.isdecimal() else set()
    if doi and "10.48550/arxiv." not in doi.lower() and "crossref" in sources:
        direct = await result.query("crossref", partial(clients.crossref.by_doi, doi))
        if direct and _matches(entry, direct[0]) and not (identifier and "arxiv" in sources):
            result.identity = result.match = direct[0]
            return result
    if identifier and "arxiv" in sources:
        records = await result.query("arxiv", partial(clients.arxiv.by_id, identifier))
        direct.extend(records)
        years.update(r.year for r in records if r.year and _matches(entry, r))

    title = entry.title.replace("{", "").replace("}", "").strip()
    requests = []
    if "semantic_scholar" in sources and (identifier or title):
        request = (
            partial(clients.s2.by_arxiv, re.sub(r"v\d+$", "", identifier))
            if identifier else partial(clients.s2.search, title)
        )
        requests.append(result.query("semantic_scholar", request))
    if "openalex" in sources and clients.openalex:
        if doi or identifier:
            direct_request = (
                partial(clients.openalex.by_arxiv, re.sub(r"v\d+$", "", identifier))
                if identifier and (not doi or "10.48550/arxiv." in doi.lower())
                else partial(clients.openalex.by_doi, doi)
            )
            requests.append(result.query("openalex", direct_request))
        elif title:
            requests.append(result.query("openalex", partial(clients.openalex.search, title)))
    if title and "dblp" in sources:
        requests.append(result.query("dblp", partial(clients.dblp.search, title)))
    if title and "crossref" in sources:
        requests.append(result.query("crossref", partial(clients.crossref.search, title)))

    candidates = [r for r in direct if _matches(entry, r)]
    for records in await asyncio.gather(*requests):
        for record in records:
            if (identifier and record.source == "semantic_scholar") or (
                (identifier or doi) and record.source == "openalex"
            ):
                direct.append(record)
            if not _matches(entry, record):
                continue
            if record.source == "crossref" and (
                record.year is None or not any(abs(record.year - y) <= 1 for y in years)
            ):
                continue
            candidates.append(record)

    def unsuitable(record: PaperMetadata) -> bool:
        return (
            entry.entry_type.lower() == "inproceedings" and record.source == "crossref"
            and record.work_type in {"book-chapter", "reference-entry", "posted-content"}
        )

    if any(r.work_type in {"proceedings-article", "journal-article"} for r in candidates):
        candidates = [r for r in candidates if not unsuitable(r)]

    def rank(record: PaperMetadata) -> tuple[bool, bool, bool, float, bool, bool]:
        return (
            not unsuitable(record),
            bool(record.venue) and not submission(record),
            record in direct,
            similarity(title, record.title),
            record.source == "dblp" if not submission(record) else record.source == "arxiv",
            bool(record.doi),
        )

    candidates.sort(key=rank, reverse=True)
    result.match = candidates[0] if candidates else None
    result.identity = next((r for r in direct if r in candidates), direct[0] if direct else result.match)
    result.doi_record = next(
        (r for r in sorted(candidates, key=lambda r: r not in direct)
         if r.doi and "10.48550/arxiv." not in r.doi.lower()),
        None,
    )
    return result
