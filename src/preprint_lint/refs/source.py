"""Walk commands in inclusion order, once per loaded source."""

from collections.abc import Iterator

from ..schemas import SourceLocation
from ..texsource import PaperSource, TexFile, iter_commands

INPUTS = {"input", "include", "subfile"}


def commands(paper: PaperSource, names: set[str]) -> Iterator[
    tuple[TexFile, str, list[str], str, int]
]:
    """Yield requested commands at their position in the expanded paper."""
    files = {f.path_rel: f for f in paper.files}

    def visit(file: TexFile) -> Iterator[tuple[TexFile, str, list[str], str, int]]:
        del files[file.path_rel]
        for cmd, opts, arg, pos in iter_commands(file.stripped_text, names | INPUTS):
            if cmd in names:
                yield file, cmd, opts, arg.strip(), pos
            if cmd in INPUTS:
                target = arg.strip().removesuffix(".tex") + ".tex"
                path = (paper.root / target).resolve()
                if path.is_relative_to(paper.root):
                    child = files.get(path.relative_to(paper.root).as_posix())
                    if child:
                        yield from visit(child)

    for file in paper.files:
        if file.path_rel in files:
            yield from visit(file)


def where(loc: SourceLocation) -> str:
    return f"{loc.file}:{loc.line}"
