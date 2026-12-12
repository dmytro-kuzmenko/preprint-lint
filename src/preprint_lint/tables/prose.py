"""Check explicit claims with uniquely identifiable evidence."""
import re
from decimal import Decimal

from ..schemas import Severity, TableMismatch
from ..texsource import PaperSource
from .latex_tables import FLOAT, TABULAR, Table, clean, precision
from .logs import LogRecord
from .matcher import Aliases, display, metric, names, norm, resolve, scale, similarity

MATH = re.compile(
    r"\\begin\{((?:equation|align|alignat|gather|multline|math|displaymath|eqnarray|flalign)\*?)\}"
    r".*?\\end\{\1\}|\\\[.*?\\\]|\\\(.*?\\\)|\$\$.*?\$\$|\$[^$]*\$", re.S)
CLAIM = re.compile(
    r"(?:(?P<verb>improves?|reduces?)\s+(?P<metric>[\w -]+?)\s+by\s+|(?P<absolute>achieves?)\s+|"
    r"(?=\d+(?:\.\d+)?\s*(?:×|x|\\times)\s*speedup))"
    r"(?P<number>\d+(?:\.\d+)?)\s*(?P<unit>percentage points?|points?|pp\b|\\?%|(?:×|x|\\times)\s*speedup)", re.I)


def _mentioned(sentence: str, methods: list[str], aliases: Aliases | None) -> list[str]:
    found = []
    for method in dict.fromkeys(methods):
        positions = [m.start() for name in names(method, aliases)
                     if (m := re.search(r"(?<!\w)" + r"[\W_]*".join(map(re.escape, name)) +
                                        r"(?!\w)", sentence, re.I))]
        if positions:
            found.append((min(positions), method))
    return [method for _, method in sorted(found)]


def _evidence(sentence: str, target: str, count: int, tables: list[Table],
              logs: list[LogRecord], aliases: Aliases | None) -> set[tuple[Decimal, ...]]:
    results = set()
    rate = metric(target) in {"success", "accuracy"}
    for table in tables:
        rows = {r[0].text: r for r in table.rows}
        methods = _mentioned(sentence, list(rows), aliases)
        if len(methods) != count:
            continue
        for i, header in enumerate(table.headers[1:], 1):
            if similarity(header, target) < .8:
                continue
            cells = [rows[n][i] for n in methods if len(rows[n]) > i]
            if len(cells) != count or any(c.value is None for c in cells):
                continue
            records = [resolve(n, header, table.caption + " " + sentence, logs, aliases)
                       for n in methods]
            if all(records):
                results.add(tuple(scale(r, header, rate or c.is_percent)
                                  for r, c in zip(records, cells) if r))
            else:
                values = tuple(Decimal(str(c.value)) for c in cells)
                percent = "%" in header or "percent" in header.lower() or any(c.is_percent for c in cells)
                if rate and not percent and all(abs(v) <= 1 for v in values):
                    values = tuple(v * 100 for v in values)
                results.add(values)
    if results:
        return results
    methods = _mentioned(sentence, [r.run for r in logs if r.run], aliases)
    if len(methods) == count:
        records = [resolve(n, target, sentence, logs, aliases) for n in methods]
        if all(records):
            results.add(tuple(scale(r, target, rate) for r in records if r))
    return results


def check_prose(paper: PaperSource, tables: list[Table], logs: list[LogRecord],
                aliases: Aliases | None = None) -> list[TableMismatch]:
    """Check explicit numeric claims against unambiguous evidence."""
    issues = []
    for file in paper.files:
        text = file.stripped_text
        for pattern in (FLOAT, TABULAR, MATH):
            text = pattern.sub(lambda m: " " * len(m[0]), text)
        for part in re.finditer(r"(?:[^.!?]|\.(?=\d))+", text):
            sentence = part[0]
            for claim in CLAIM.finditer(sentence):
                absolute = bool(claim["absolute"])
                speedup = "speedup" in claim["unit"].lower()
                target = claim["metric"] or "latency"
                if absolute:
                    after = re.match(r"\s*([\w-]+(?:\s+rate)?)", sentence[claim.end():])
                    if not after:
                        continue
                    target = after[1]
                evidence = _evidence(clean(sentence), target, 1 if absolute else 2,
                                     tables, logs, aliases)
                if len(evidence) != 1:
                    continue
                values = evidence.pop()
                if absolute:
                    expected = values[0]
                elif speedup:
                    if not values[0]:
                        continue
                    expected = values[1] / values[0]
                else:
                    expected = values[0] - values[1]
                    if claim["verb"].lower().startswith("reduce"):
                        expected = -expected
                    if "%" in claim["unit"]:
                        if not values[1]:
                            continue
                        expected *= 100 / values[1]
                number = claim["number"]
                rounded = display(expected, precision(number))
                if Decimal(number) != Decimal(rounded):
                    issues.append(TableMismatch(
                        kind="prose_claim_mismatch", severity=Severity.warning,
                        location=file.location(part.start() + claim.start("number")),
                        column=target, paper_value=number, log_value=rounded,
                        message=f"The {target} claim gives {number}, expected {rounded} {clean(claim['unit'])}."))
    return issues
