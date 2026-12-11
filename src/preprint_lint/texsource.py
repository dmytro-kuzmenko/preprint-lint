"""Read-only TeX traversal with stable character offsets."""

import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from .schemas import SourceLocation


@dataclass
class TexFile:
    path_rel: str
    raw_text: str
    stripped_text: str

    def location(self, offset: int) -> SourceLocation:
        start = self.raw_text.rfind("\n", 0, offset) + 1
        return SourceLocation(
            file=self.path_rel,
            line=self.raw_text.count("\n", 0, offset) + 1,
            column=offset - start + 1,
            snippet=self.raw_text[start:].partition("\n")[0],
        )


@dataclass
class PaperSource:
    root: Path
    files: list[TexFile] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    cycles: list[str] = field(default_factory=list)


_TOKEN = re.compile(
    r"\\begin\s*\{comment\}|\\end\s*\{comment\}|\\[a-zA-Z]+|\\.|%[^\n]*"
)


def strip_comments(text: str) -> str:
    chars = list(text)
    depth = 0
    comment = False
    start = 0
    for match in _TOKEN.finditer(text):
        token = match[0]
        if not (depth or comment):
            start = match.start()
        if comment:
            if not (token.startswith(r"\end") and token.endswith("{comment}")):
                continue
            comment = False
        elif token.startswith(r"\begin") and token.endswith("{comment}"):
            comment = True
        elif token == r"\iffalse" or (depth and token.startswith(r"\if")):
            depth += 1
        elif depth and token == r"\fi":
            depth -= 1
        elif not token.startswith("%"):
            continue
        if not (depth or comment):
            chars[start : match.end()] = re.sub(
                r"[^\r\n]", " ", text[start : match.end()]
            )
    if depth or comment:
        chars[start:] = re.sub(r"[^\r\n]", " ", text[start:])
    return "".join(chars)


def _end(text: str, pos: int) -> int | None:
    stack = []
    while pos < len(text):
        char = text[pos]
        if char == "\\":
            pos += 2
            continue
        if char == "{":
            stack.append("}")
        elif char == "[" and (not stack or stack[-1] == "]"):
            stack.append("]")
        elif stack and char == stack[-1]:
            stack.pop()
            if not stack:
                return pos
        pos += 1
    return None


def iter_commands(
    text: str, names: Collection[str]
) -> Iterator[tuple[str, list[str], str, int]]:
    """Yield base command names, arguments without delimiters, and offsets."""
    for match in re.finditer(r"\\([a-zA-Z]+)\*?|\\.", text):
        if not match[1] or match[1] not in names:
            continue
        pos = match.end()
        options = []
        while pos < len(text):
            if text[pos].isspace():
                pos += 1
                continue
            if text[pos] not in "[{":
                break
            end = _end(text, pos)
            if end is None:
                break
            arg = text[pos + 1 : end]
            if text[pos] == "{":
                yield match[1], options, arg, match.start()
                break
            options.append(arg)
            pos = end + 1


def load_paper(main_tex: Path, root: Path | None = None) -> PaperSource:
    if root is None:
        root, main_tex = main_tex.parent, Path(main_tex.name)
    paper = PaperSource(root.resolve())
    seen, active = set(), set()

    def visit(path: Path) -> None:
        path = (paper.root / path).resolve()
        if not path.is_relative_to(paper.root):
            paper.missing.append(str(path))
            return
        name = path.relative_to(paper.root).as_posix()
        if path in active:
            paper.cycles.append(name)
        if path in seen:
            return
        seen.add(path)
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            paper.missing.append(name)
            return
        active.add(path)
        source = TexFile(name, raw, strip_comments(raw))
        paper.files.append(source)
        for _, _, arg, _ in iter_commands(
            source.stripped_text, {"input", "include", "subfile"}
        ):
            target = arg.strip()
            visit(Path(target if target.endswith(".tex") else target + ".tex"))
        active.remove(path)

    visit(main_tex)
    return paper
