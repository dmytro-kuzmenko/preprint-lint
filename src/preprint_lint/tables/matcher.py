"""Resolve method, metric and context before comparing displayed values."""
import re
from collections.abc import Mapping, Sequence
from decimal import Decimal
from difflib import SequenceMatcher

from ..schemas import Severity, TableMismatch
from .latex_tables import Table
from .logs import LogRecord

Aliases = Mapping[str, str | Sequence[str]]


def norm(text: str) -> str:
    return re.sub(r"[\W_]", "", text.casefold())


def names(row: str, aliases: Aliases | None) -> set[str]:
    result = {norm(row)}
    if norm(row) == "ours":
        result.add("moe")
    for key, values in (aliases or {}).items():
        if norm(key) == norm(row):
            result.update(norm(x) for x in ([values] if isinstance(values, str) else values))
    return result - {""}


def metric(text: str) -> str:
    text = re.sub(r"\b(?:higher|lower)(?: is better)?\b", "", text.lower().replace("_", " "))
    text = re.sub(r"\b(?:mean|std|rate|percent|ms|seconds?|s|milliseconds?)\b", "", text)
    text = re.sub(r"\bsr\b", "success", text)
    return norm(re.sub(r"\bacc\b", "accuracy", text))


def similarity(header: str, key: str) -> float:
    a, b = metric(header), metric(key)
    if not a or not b:
        return 0
    if a == b:
        return 1
    if min(len(a), len(b)) >= 2 and (a.endswith(b) or b.endswith(a)):
        return .95
    return SequenceMatcher(None, a, b).ratio()


def resolve(row: str, header: str, caption: str, logs: list[LogRecord],
            aliases: Aliases | None = None, std: bool = False) -> LogRecord | None:
    options = names(row, aliases)
    candidates = []
    for record in logs:
        if bool(re.search(r"(?:^|[./_ -])std$", record.key, re.I)) != std:
            continue
        identity = norm(record.run or record.key)
        rank = 3 if identity == norm(row) else 2 if identity in options else 0
        parts = re.split(r"[./_ -]+", record.run or record.key)
        if not rank and any(norm(part) in options for part in parts):
            rank = 1
        namespace = re.split(r"[./]", record.key)[:-1]
        if not rank and (record.run or any(
            p.lower() not in {"eval", "test", "train", "val", "validation", "metrics", "summary"}
            for p in namespace
        )):
            continue
        score = similarity(header, record.key)
        if score < .8:
            continue
        context = " ".join(record.context.values()) + " " + record.key + " " + (record.run or "")
        tokens = set(re.findall(r"[a-z0-9]+", context.lower()))
        overlap = sum(2 * (x in norm(header)) + (x in norm(caption)) for x in tokens if len(x) > 1)
        candidates.append(((rank, overlap, score), record))
    if not candidates:
        return None
    best = max(rank for rank, _ in candidates)
    matches = [r for rank, r in candidates if rank == best]
    return matches[0] if len({r.value for r in matches}) == 1 else None


def scale(record: LogRecord, header: str, percent: bool = False,
          *, mean: LogRecord | None = None) -> Decimal:
    """Use the mean's units for both the mean and its deviation."""
    value = Decimal(str(record.value))
    reference = mean or record
    header = header.lower().replace("_", " ")
    if (percent or "%" in header or "percent" in header) and abs(reference.value) <= 1:
        return value * 100
    key = reference.key.lower().replace("_", " ")
    if re.search(r"\b(ms|milliseconds?)\b", header) and re.search(r"\b(s|seconds?)\b", key):
        return value * 1000
    if re.search(r"\b(s|seconds?)\b", header) and re.search(r"\b(ms|milliseconds?)\b", key):
        return value / 1000
    return value


def display(value: Decimal, decimals: int) -> str:
    return f"{round(value, decimals):.{max(0, decimals)}f}"


def match_table(table: Table, logs: list[LogRecord], rounding_tolerance: float = 1.0,
                aliases: Aliases | None = None) -> list[TableMismatch]:
    """Compare means and deviations in units of the last displayed digit."""
    issues = []
    for i, header in enumerate(table.headers[1:], 1):
        missing = []
        for row in table.rows:
            if len(row) <= i or row[i].value is None:
                continue
            name, cell = row[0].text, row[i]
            mean = resolve(name, header, table.caption, logs, aliases)
            if mean is None:
                missing.append((name, cell.location))
                continue
            for std, value, digits in [(False, cell.value, cell.decimals),
                                       (True, cell.std, cell.std_decimals)]:
                if value is None:
                    continue
                record = resolve(name, header, table.caption, logs, aliases, True) if std else mean
                if record is None:
                    continue
                actual = Decimal(str(value))
                scaled = scale(record, header, cell.is_percent, mean=mean)
                expected = display(scaled, digits)
                if actual == Decimal(expected):
                    continue
                tolerance = Decimal(str(rounding_tolerance)).scaleb(-digits)
                drift = abs(actual - scaled) <= tolerance
                shown = display(actual, digits)
                issues.append(TableMismatch(
                    kind="rounding_drift" if drift else "value_mismatch",
                    severity=Severity.warning if drift else Severity.error,
                    message=f"{name} {header} ({record.key}) shows {shown}, expected {expected} "
                            f"from {record.source} (run {record.run or name}, raw {record.value}).",
                    location=cell.location, table_label=table.label, row=name, column=header,
                    paper_value=shown, log_value=expected, log_source=record.source,
                    tolerance=float(tolerance)))
        if missing:
            issues.append(TableMismatch(
                kind="missing_in_logs", severity=Severity.info, table_label=table.label,
                column=header, location=missing[0][1],
                message=f"No unique log match for {header} across {', '.join(n for n, _ in missing)}."))
    return issues
