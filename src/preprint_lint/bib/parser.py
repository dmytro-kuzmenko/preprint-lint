"""Discover and parse bibliography resources without changing keys."""

import re
from pathlib import Path

from bibtexparser.bparser import BibTexParser

from ..schemas import BibEntry, SourceLocation
from ..texsource import PaperSource, iter_commands


def normalize_title(title: str) -> str:
    return " ".join(
        re.findall(r"[^\W_]+", title.replace("{", "").replace("}", "").casefold())
    )


def discover_bibliographies(paper: PaperSource) -> list[Path]:
    paths = []
    for file in paper.files:
        for _, _, arg, _ in iter_commands(
            file.stripped_text, {"bibliography", "addbibresource"}
        ):
            for name in map(str.strip, arg.split(",")):
                path = (
                    paper.root / (name if name.endswith(".bib") else name + ".bib")
                ).resolve()
                if path.is_relative_to(paper.root) and path not in paths:
                    paths.append(path)
    return paths


def parse_bib(path: Path, root: Path | None = None) -> list[BibEntry]:
    raw = path.read_text(encoding="utf-8")
    name = path.resolve().relative_to((root or path.parent).resolve()).as_posix()
    parser = BibTexParser(common_strings=True, ignore_nonstandard_types=False)
    starts: list[int] = []
    # bibtexparser 1.x exposes offsets only through its pyparsing grammar.
    parser._expr.entry.add_parse_action(lambda s, loc, tokens: starts.append(loc))
    text = raw.removeprefix("\ufeff").expandtabs()
    records = parser.parse(text).entries
    entries = []
    for record, start, end in zip(
        records, starts, starts[1:] + [len(text)] if starts else [], strict=True
    ):
        line = text.count("\n", 0, start) + 1
        lines: dict[str, int] = {}
        for match in re.finditer(r",\s*([\w-]+)\s*=", text[start:end]):
            lines[match[1].lower()] = line + text.count(
                "\n", start, start + match.start(1)
            )
        entries.append(
            BibEntry(
                key=record["ID"],
                entry_type=record["ENTRYTYPE"],
                fields={
                    k.lower(): v
                    for k, v in record.items()
                    if k not in {"ID", "ENTRYTYPE"}
                },
                location=SourceLocation(file=name, line=line),
                field_lines=lines,
            )
        )
    return entries


def load_bibliography(paper: PaperSource) -> list[BibEntry]:
    """Keep duplicates for local checks across all resources."""
    entries = []
    for path in discover_bibliographies(paper):
        try:
            entries.extend(parse_bib(path, paper.root))
        except FileNotFoundError:
            paper.missing.append(path.relative_to(paper.root).as_posix())
    return entries
