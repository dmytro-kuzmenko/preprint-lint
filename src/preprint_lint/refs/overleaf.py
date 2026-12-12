"""Inspect literal asset paths and shell escape requests without execution."""

import re
from collections.abc import Iterator
from pathlib import Path

from ..schemas import RefIssue, Severity, SourceLocation
from ..texsource import PaperSource
from .source import INPUTS, commands

_EXTENSIONS = (".pdf", ".png", ".jpg", ".jpeg", ".eps")


def _case_match(root: Path, path: Path) -> Path | None:
    current = root
    for part in path.parts:
        if not current.is_dir() or not current.resolve().is_relative_to(root):
            return None
        entries = list(current.iterdir())
        if part == ".." or any(p.name == part for p in entries):
            current /= part
        else:
            matches = sorted(p for p in entries if p.name.casefold() == part.casefold())
            if not matches:
                return None
            current = matches[0]
    return current if current.resolve().is_relative_to(root) and current.is_file() else None


def _warning(loc: SourceLocation, name: str, message: str) -> RefIssue:
    return RefIssue(kind="overleaf_hostile", severity=Severity.warning, name=name,
                    location=loc, message=message)


def _graphics(name: str, directories: list[Path]) -> Iterator[Path]:
    suffixes = ("",) if Path(name).suffix else _EXTENSIONS
    for directory in directories:
        for ext in suffixes:
            yield directory / (name + ext)


def graphic_paths(paper: PaperSource) -> Iterator[Path]:
    """Collect literal graphics for report overwrite protection."""
    directories = [Path(".")]
    for _, cmd, _, arg, _ in commands(paper, {"graphicspath", "includegraphics"}):
        if cmd == "graphicspath":
            directories = [Path("."), *(Path(p) for p in re.findall(r"\{([^{}]*)\}", arg))]
        else:
            for path in _graphics(re.sub(r"\\+", "/", arg.strip()), directories):
                yield paper.root / path


def _asset(root: Path, loc: SourceLocation, cmd: str, name: str,
           directories: list[Path]) -> Iterator[RefIssue]:
    normalized = re.sub(r"\\+", "/", name)
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:/", normalized):
        yield _warning(loc, name, f"Absolute path {name} is not portable.")
        return
    if "\\" in name:
        yield _warning(loc, name, f"Replace backslashes in {name} with forward slashes: {normalized}.")
    if " " in name:
        yield _warning(loc, name, f"Spaces in path {name} can cause portability problems.")
    if cmd == "includegraphics":
        paths = list(_graphics(normalized, directories))
    else:
        ext = ".tex" if cmd in INPUTS else ".bib"
        paths = [Path(normalized.removesuffix(ext) + ext)]
    paths = [p for p in paths if (root / p).resolve().is_relative_to(root)]
    mismatch = None
    for path in paths:
        actual = _case_match(root, path)
        if actual:
            if actual.relative_to(root).parts == path.parts:
                return
            mismatch = actual.relative_to(root).as_posix()
    if mismatch:
        yield _warning(loc, name, f"Path case mismatch for {name}, use {mismatch}.")
        return
    yield RefIssue(kind="missing_asset", severity=Severity.error, name=name,
                   location=loc, message=f"Missing {cmd} target {name}.")


def check_assets(paper: PaperSource) -> Iterator[RefIssue]:
    """Check literal dependencies and flag shell escape without executing TeX."""
    directories = [Path(".")]
    names = INPUTS | {"graphicspath", "includegraphics", "bibliography", "usepackage", "RequirePackage"}
    for file, cmd, options, arg, pos in commands(paper, names):
        loc = file.location(pos)
        if cmd == "graphicspath":
            directories = [Path("."), *(Path(p) for p in re.findall(r"\{([^{}]*)\}", arg))]
        elif cmd in {"usepackage", "RequirePackage"}:
            for package in map(str.strip, arg.split(",")):
                if package in {"minted", "svg", "pythontex"} or (
                    package == "epstopdf" and re.search(r"shell[-_ ]?escape", ",".join(options), re.I)
                ):
                    yield _warning(loc, package, f"Package {package} requires shell escape.")
        else:
            for name in arg.split(",") if cmd == "bibliography" else [arg]:
                yield from _asset(paper.root, loc, cmd, name.strip(), directories)
    for file in paper.files:
        for match in re.finditer(r"\\write\s*18(?!\d)", file.stripped_text):
            yield _warning(file.location(match.start()), "write18", r"\write18 requests shell escape.")
