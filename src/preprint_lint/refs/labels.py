"""Resolve labels, float numbering and references."""

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field

from ..schemas import RefIssue, Severity, SourceLocation
from ..texsource import PaperSource
from .source import commands, where

_REFS = set("ref eqref autoref cref Cref cpageref pageref nameref vref crefrange Crefrange".split())
_FLOATS = {"figure", "table", "subfigure", "subtable"}
_CONTEXT = _FLOATS | {"equation", "align", "gather", "algorithm", "listing", "lstlisting"}
_MANUAL = re.compile(r"\b(?:Table|Fig\.?|Figure|Eq\.?|Equation)[~\s]+(?:\(\d+\)|\d+\b)", re.I)


@dataclass
class Context:
    kind: str
    location: SourceLocation
    number: int = 0
    caption: bool = False
    labels: list[tuple[str, SourceLocation]] = field(default_factory=list)


def check_labels(paper: PaperSource) -> Iterator[RefIssue]:
    """Resolve forward references before checking float order and usage."""
    definitions: dict[str, tuple[SourceLocation, Context | None]] = {}
    references: list[tuple[str, SourceLocation]] = []
    stack: list[Context] = []
    floats: list[Context] = []
    counts: dict[str, int] = defaultdict(int)
    names = _REFS | {"begin", "end", "label", "caption", "subcaption"}
    for file, cmd, _, arg, pos in commands(paper, names):
        loc = file.location(pos)
        if cmd in {"begin", "end"}:
            env = arg.rstrip("*")
            if env in _CONTEXT:
                if cmd == "begin":
                    counts[env] += 1
                    ctx = Context(env, loc, counts[env])
                    stack.append(ctx)
                    if env in _FLOATS:
                        floats.append(ctx)
                elif stack and stack[-1].kind == env:
                    stack.pop()
            continue
        if cmd in _REFS:
            keys = arg.split(",")
            if cmd.lower() == "crefrange":
                pair = re.match(r"\\[Cc]refrange\*?\s*\{[^}]*\}\s*\{([^}]*)\}",
                                file.stripped_text[pos:])
                if pair:
                    keys.append(pair[1])
            references.extend((key.strip(), loc) for key in keys if key.strip())
            continue

        current = stack[-1] if stack else None
        if cmd != "label":
            if current:
                current.caption = True
            continue
        if arg in definitions:
            yield RefIssue(kind="duplicate_label", severity=Severity.error, name=arg,
                           location=loc, message=f"Duplicate {arg}, first seen at {where(definitions[arg][0])}.")
        else:
            definitions[arg] = loc, current
        if current:
            current.labels.append((arg, loc))
            if current.kind in _FLOATS and not current.caption:
                yield RefIssue(kind="numbering_gap", severity=Severity.warning, name=arg,
                               location=loc, message=rf"\label{{{arg}}} precedes \caption or lacks one.",
                               suggestion=r"Place \label after \caption to bind the float number.")

    seen: set[str] = set()
    cited: dict[str, set[int]] = defaultdict(set)
    for key, loc in references:
        if key not in definitions:
            yield RefIssue(kind="undefined_ref", severity=Severity.error, name=key,
                           location=loc, message=f"Undefined reference to {key}.")
            continue
        seen.add(key)
        _, context = definitions[key]
        if context and context.kind in _FLOATS:
            numbers = cited[context.kind]
            if context.number not in numbers:
                missing = next((i for i in range(1, context.number) if i not in numbers), None)
                if missing:
                    yield RefIssue(kind="numbering_gap", severity=Severity.warning, name=key,
                                   location=loc, message=f"{context.kind.title()} {context.number} referenced before {context.kind} {missing}.")
                numbers.add(context.number)

    for key, (loc, context) in definitions.items():
        if key not in seen and (not context or context.kind not in _FLOATS):
            yield RefIssue(kind="unused_label", severity=Severity.info, name=key,
                           location=loc, message=f"Unused {context.kind if context else 'section'} label {key}.")
    for ctx in floats:
        if ctx.labels and not any(key in seen for key, _ in ctx.labels):
            key, loc = ctx.labels[0]
            yield RefIssue(kind="float_not_referenced", severity=Severity.warning, name=key,
                           location=loc, message=f"Unreferenced {ctx.kind} {key}.")
        elif ctx.caption and not ctx.labels:
            yield RefIssue(kind="float_not_referenced", severity=Severity.warning,
                           location=ctx.location, message=f"Captioned {ctx.kind} has no label.")
    for file in paper.files:
        for match in _MANUAL.finditer(file.stripped_text):
            yield RefIssue(kind="numbering_gap", severity=Severity.info, name=match[0],
                           location=file.location(match.start()),
                           message=rf"Hard-coded {match[0]} may become stale.", suggestion=r"Use \ref.")
