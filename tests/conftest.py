"""Shared read-only paper fixtures."""

from hashlib import file_digest
from pathlib import Path

import pytest


@pytest.fixture
def sample_paper_dir() -> Path:
    return Path(__file__).parent / "fixtures" / "sample_paper"


def file_hashes(directory: Path) -> dict[str, str]:
    """Return SHA-256 digests indexed by relative source path."""
    hashes = {}
    for path in sorted(directory.rglob("*")):
        if path.suffix.lower() in {".tex", ".bib"} and path.is_file():
            with path.open("rb") as stream:
                hashes[path.relative_to(directory).as_posix()] = file_digest(
                    stream, "sha256"
                ).hexdigest()
    return hashes


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    import socket

    from ipaddress import ip_address

    def guard(original):
        def connect(sock, address):
            if sock.family == getattr(socket, "AF_UNIX", None):
                return original(sock, address)
            if isinstance(address, tuple):
                host = address[0]
                try:
                    local = ip_address(host).is_loopback
                except ValueError:
                    local = host == "localhost"
                if local:
                    return original(sock, address)
            pytest.fail("Real socket connection attempted during offline tests")
        return connect

    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, guard(getattr(socket.socket, name)))


@pytest.fixture
def http_data():
    return Path(__file__).parent / "fixtures" / "http"


@pytest.fixture
def mock_clients(tmp_path, http_data):
    import asyncio

    import httpx

    from preprint_lint.bib.clients import (
        ArxivClient,
        CrossrefClient,
        DblpClient,
        DiskCache,
        SemanticScholarClient,
        OpenAlexClient,
    )
    from preprint_lint.bib.verifier import Clients

    def respond(request):
        url = request.url
        if url.host == "export.arxiv.org":
            atom = (http_data / "arxiv.xml").read_text(encoding="utf-8")
            aid = url.params["id_list"]
            if aid == "1706.03762":
                return httpx.Response(200, text=atom)
            title, year, venue = {
                "2307.15818": (
                    "RT-2: Vision-Language-Action Models Transfer Web Knowledge to Robotic Control",
                    "2023",
                    "",
                ),
                "2406.09246": (
                    "OpenVLA: An Open-Source Vision-Language-Action Model",
                    "2024",
                    "",
                ),
                "1701.06538": (
                    "Outrageously Large Neural Networks: The Sparsely-Gated Mixture-of-Experts Layer",
                    "2017",
                    "",
                ),
                "2306.03310": (
                    "LIBERO: Benchmarking Knowledge Transfer for Lifelong Robot Learning",
                    "2023",
                    "",
                ),
            }[aid]
            return httpx.Response(
                200,
                text=atom.replace("1706.03762", aid)
                .replace("2017", year)
                .replace("Attention Is All You Need", title)
                .replace("Advances in Neural Information Processing Systems", venue),
            )
        if url.host == "dblp.org":
            assert url.path == "/search/publ/api"
            assert url.params["format"] == "json" and url.params["h"] == "5"
            prefix = url.params["q"].split()[0].rstrip(":").lower()
            path = http_data / f"dblp-{prefix}.json"
            if not path.exists():
                path = http_data / "dblp-empty.json"
            return httpx.Response(200, content=path.read_bytes())
        if url.host == "api.semanticscholar.org":
            if "/arXiv:" in url.path:
                assert url.params["fields"] == "title,authors,year,venue,externalIds,publicationVenue"
                return httpx.Response(404)
            return httpx.Response(200, content=(http_data / "s2.json").read_bytes())
        if url.host == "api.openalex.org":
            if url.path == "/works":
                return httpx.Response(200, content=(http_data / "openalex.json").read_bytes())
            return httpx.Response(404)
        assert url.host == "api.crossref.org"
        if url.path == "/works":
            return httpx.Response(
                200, content=(http_data / "crossref.json").read_bytes()
            )
        assert url.path.endswith("10.1109/CVPR.2016.90")
        return httpx.Response(
            200,
            json={
                "message": {"title": ["Deep Residual Learning for Image Recognition"]}
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    cache = DiskCache(tmp_path)
    yield Clients(
        *(
            cls(client, cache=cache, min_interval=0)
            for cls in (CrossrefClient, ArxivClient, SemanticScholarClient, DblpClient, OpenAlexClient)
        )
    )
    asyncio.run(client.aclose())
