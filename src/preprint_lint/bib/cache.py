"""SQLite cache for normalized lookup results."""

import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from pydantic import TypeAdapter

from ..schemas import PaperMetadata

_records = TypeAdapter(list[PaperMetadata])


class DiskCache:
    def __init__(self, cache_dir: Path | None = None, ttl: float = 86400 * 7):
        xdg = os.getenv("XDG_CACHE_HOME")
        directory = cache_dir or (
            Path(xdg) / "preprint-lint" if xdg else Path(".preprint-lint-cache")
        )
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "metadata.sqlite3"
        self.ttl = ttl
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, created REAL, value TEXT)"
            )

    def get(self, key: str) -> list[PaperMetadata] | None:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT value FROM cache WHERE key=? AND created>?",
                (key, time.time() - self.ttl),
            ).fetchone()
        return _records.validate_json(row[0]) if row else None

    def put(self, key: str, values: list[PaperMetadata]) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT OR REPLACE INTO cache VALUES (?, ?, ?)",
                (key, time.time(), _records.dump_json(values).decode()),
            )
