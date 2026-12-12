"""Compare decorated math symbols across source contexts."""

import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

from ..schemas import RefIssue, Severity, SourceLocation
from ..texsource import PaperSource, iter_commands
from .source import where

_MATH = re.compile(
    r"(?<!\\)\$\$(.*?)\$\$|(?<!\\)\$(.*?)(?<!\\)\$|\\\((.*?)\\\)|\\\[(.*?)\\\]"
    r"|\\begin\s*\{(?P<env>(?:equation|align|gather)\*?)\}(.*?)\\end\s*\{(?P=env)\}", re.S
)
_ATOM = r"(?:\\[a-zA-Z]+|[a-zA-Z])"
_DEC = r"\\(?:mathbf|boldsymbol|bm|mathcal|mathrm|hat|tilde|bar|vec|widehat|widetilde|overline|mathbb|mathsf|mathit)\b"
_SCRIPT = r"(?:\{[^{}]*\}|\\[a-zA-Z]+|\w)"
_SYMBOL = re.compile(
    rf"(?P<style>(?:{_DEC}\s*(?:\{{\s*)?)*)(?P<base>{_ATOM})"
    rf"(?P<scripts>(?:\}}*\s*[_^]\s*{_SCRIPT})*)"
)
_SKIP = re.compile(r"\\(?:text\w*|operatorname|label|ref|eqref)\s*\{[^{}]*\}"
                   r"|\\mathrm\s*\{[a-zA-Z: -]{2,}\}")
_MACRO = re.compile(r"\\newcommand\*?\s*\{?\s*(\\[a-zA-Z]+)")


@dataclass
class Use:
    style: tuple[str, ...]
    section: int
    loc: SourceLocation
    spelling: str


def check_notation(paper: PaperSource) -> Iterator[RefIssue]:
    """Compare symbol styles between sections and count macro uses."""
    symbols: dict[str, list[Use]] = defaultdict(list)
    macros: dict[str, list[SourceLocation]] = defaultdict(list)
    tokens: Counter[str] = Counter()
    for file in paper.files:
        text = file.stripped_text
        tokens.update(re.findall(r"\\[a-zA-Z]+", text))
        for definition in _MACRO.finditer(text):
            macros[definition[1]].append(file.location(definition.start()))
        sections = [p for *_, p in iter_commands(text, {"section", "subsection", "subsubsection", "chapter"})]
        for math in _MATH.finditer(text):
            group = math.lastindex
            if group is None:
                continue
            body = _SKIP.sub(lambda m: " " * len(m[0]), math[group])
            section = sum(p < math.start() for p in sections)
            for match in _SYMBOL.finditer(body):
                style = tuple(re.findall(_DEC, match["style"]))
                sub = re.search(rf"_\s*({_SCRIPT})", match["scripts"])
                name = match["base"]
                if sub:
                    name += "_" + "".join(sub[1].strip("{}").split())
                loc = file.location(math.start(group) + match.start())
                spelling = match[0]
                for _ in range(spelling.count("{") - spelling.count("}")):
                    if not body.startswith("}", match.start() + len(spelling)):
                        break
                    spelling += "}"
                symbols[name].append(Use(style, section, loc, spelling))

    for name, uses in symbols.items():
        counts = Counter(u.style for u in uses)
        if len(counts) < 2:
            continue
        primary = counts.most_common(1)[0][0]
        for use in uses:
            if use.style == primary:
                continue
            other = next((u for u in uses if u.style == primary and
                          (u.loc.file, u.section) != (use.loc.file, use.section)), None)
            if other:
                yield RefIssue(kind="inconsistent_notation", severity=Severity.warning,
                               name=name, location=use.loc,
                               message=f"{name} appears as {other.spelling} at {where(other.loc)} and {use.spelling} at {where(use.loc)}.")
                break
    for name, locations in macros.items():
        for loc in locations[1:]:
            yield RefIssue(kind="inconsistent_notation", severity=Severity.info, name=name,
                           location=loc, message=f"Macro {name} defined twice, first at {where(locations[0])}.")
        if tokens[name] == len(locations):
            yield RefIssue(kind="inconsistent_notation", severity=Severity.info, name=name,
                           location=locations[0], message=f"Unused macro {name}.")
