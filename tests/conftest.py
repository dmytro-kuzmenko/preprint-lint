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
