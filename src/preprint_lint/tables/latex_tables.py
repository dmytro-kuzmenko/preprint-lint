"""Offset-preserving tabular extraction."""
import re
from dataclasses import dataclass
from itertools import zip_longest

from ..schemas import SourceLocation
from ..texsource import PaperSource, TexFile, _end, iter_commands


@dataclass
class Cell:
    raw: str
    text: str
    value: float | None
    std: float | None
    bold: bool
    underline: bool
    decimals: int
    is_percent: bool
    location: SourceLocation
    std_decimals: int = 0


@dataclass
class Table:
    caption: str
    label: str | None
    column_spec: str
    headers: list[str]
    rows: list[list[Cell]]
    notes: str = ""


NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
VALUE = re.compile(rf"({NUMBER})\s*%?(?:\s*(?:±|\+-)\s*({NUMBER})\s*%?)?")
TABULAR = re.compile(r"\\begin\s*\{(tabular\*?|tabularx|longtable)\}(.*?)\\end\s*\{\1\}", re.S)
FLOAT = re.compile(r"\\begin\s*\{(table\*?)\}.*?\\end\s*\{\1\}", re.S)
RULE = re.compile(
    r"\\(?:toprule|midrule|bottomrule|hline|addlinespace)\b(?:\s*\[[^]]*\])?"
    r"|\\(?:cmidrule|cline)\b(?:\s*\[[^]]*\])?(?:\s*\([^)]*\))?\s*\{[\d -]+\}"
)


def precision(number: str) -> int:
    mantissa, _, exponent = number.lower().partition("e")
    return len(mantissa.partition(".")[2]) - int(exponent or 0)


def clean(text: str) -> str:
    text = re.sub(
        r"\\multi(?:column|row)\b(?:\s*\[[^]]*\])?\s*\{[^{}]*\}"
        r"(?:\s*\[[^]]*\])?\s*\{(?:[^{}]|\{[^{}]*\})*\}(?:\s*\[[^]]*\])?", "", text)
    text = re.sub(r"\\SI(?:\[[^]]*\])?\{([^{}]*)\}\{([^{}]*)\}",
                  lambda m: m[1] + ("%" if "%" in m[2] or "percent" in m[2] else ""), text)
    text = re.sub(r"\\(?:textbf|mathbf|bfseries|bf|underline|textit|emph|mathrm|text|num|texttt|mathit|rlap)\b(?:\[[^]]*\])?", "", text)
    for cmd, symbol in [(r"\uparrow", "↑"), (r"\downarrow", "↓"), (r"\pm", "±"),
                        (r"\%", "%"), (r"\&", "&"), (r"\_", "_"), ("−", "-")]:
        text = text.replace(cmd, symbol)
    text = re.sub(r"\\[,!; ]|[{}$]", "", text)
    return " ".join(re.sub(r"\s*\^?(?:\\dagger|\\ddagger|[*†‡])+\s*$", "", text).split())


def parse_cell(raw: str, location: SourceLocation) -> Cell:
    """Parse a displayed mean, optional deviation and formatting."""
    text = clean(raw)
    match = VALUE.fullmatch(text)
    mean, std = match.groups() if match else (None, None)
    return Cell(raw, text, float(mean) if mean else None, float(std) if std else None,
                bool(re.search(r"\\(?:textbf|mathbf|bfseries|bf)\b", raw)),
                r"\underline" in raw, precision(mean or ""), "%" in text, location,
                precision(std or ""))


def direction(header: str) -> str:
    """Prefer explicit optimization hints over metric names."""
    name = clean(header).lower().replace("_", " ")
    if re.search(r"↑|\bhigher\b", name):
        return "max"
    if re.search(r"↓|\blower\b", name):
        return "min"
    if re.search(r"\b(loss|error|latency|time|ms|s|sec|seconds?|gib|gb|mb|vram|mem|memory|"
                 r"fid|perplexity|mse|rmse|mae|ppl|flops|params|err)\b", name):
        return "min"
    if re.search(r"\b(acc|accuracy|success|sr|f1|bleu|reward|return|auc|iou|map|rouge|score|"
                 r"set [ab]|hard|alone|arbiter|overall|avg|mean|precision|recall)\b", name):
        return "max"
    return "unknown"


def _rows(file: TexFile, body: str, offset: int) -> list[list[Cell]]:
    body = RULE.sub(lambda m: " " * len(m[0]), body)
    rows, row = [], []
    depth = start = 0
    for token in re.finditer(r"\\\\(?:\s*\[[^]]*\])?|\\.|[{}&]|\Z", body):
        if token[0] in ("{", "}"):
            depth += 1 if token[0] == "{" else -1
        if depth or (token[0] not in ("", "&") and not token[0].startswith("\\\\")):
            continue
        chunk = body[start:token.start()]
        pos = offset + start + len(chunk) - len(chunk.lstrip())
        raw = chunk.strip()
        span = re.match(r"\\multicolumn\s*\{(\d+)\}", raw)
        row.extend([parse_cell(raw, file.location(pos))] * (int(span[1]) if span else 1))
        if token[0] != "&":
            if any(cell.raw for cell in row):
                rows.append(row)
            row = []
        start = token.end()
    return rows


def extract_tables(paper: PaperSource) -> list[Table]:
    """Extract tabular cells and their original source locations."""
    tables = []
    for file in paper.files:
        text = file.stripped_text
        floats = list(FLOAT.finditer(text))
        for match in TABULAR.finditer(text):
            container = next((f for f in floats if f.start() < match.start() < f.end()), match)
            meta = {name: arg for name, _, arg, _ in iter_commands(container[0], {"caption", "label"})}
            body = match[2]
            pos = 0
            specs = []
            while len(specs) < (2 if match[1] in ("tabular*", "tabularx") else 1):
                pos += len(body[pos:]) - len(body[pos:].lstrip())
                if body[pos:pos+1] not in ("[", "{"):
                    break
                end = _end(body, pos)
                if end is None:
                    break
                if body[pos] == "{":
                    specs.append(body[pos+1:end])
                pos = end + 1
            rows = _rows(file, body[pos:], match.start(2) + pos)
            notes = container[0][:match.start()-container.start()] + "\n" + container[0][match.end()-container.start():]
            notes += "\n" + "\n".join(r[0].raw for r in rows if r[0] is r[-1])
            rows = [r for r in rows if not r[0].raw.startswith(r"\caption")
                    and not (r[0] is r[-1] and r"\multicolumn" in r[0].raw
                             and r"\footnotesize" in r[0].raw)]
            first = next((i for i, r in enumerate(rows) if any(c.value is not None for c in r[1:])), 1)
            width = max(map(len, rows), default=0)
            headers = [" / ".join(dict.fromkeys(c.text for c in col if c and c.text))
                       for col in zip_longest(*rows[:first])]
            headers.extend([""] * (width - len(headers)))
            tables.append(Table(meta.get("caption", ""), meta.get("label"),
                                specs[-1] if specs else "", headers, rows[first:], notes))
    return tables
