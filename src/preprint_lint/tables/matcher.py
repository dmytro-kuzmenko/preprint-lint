"""Resolve method, metric and context before comparing displayed values."""
import re
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher

from ..schemas import Severity, TableMatch, TableMismatch, TableSummary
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


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.casefold()))


def _row_rank(row: str, options: set[str], record: LogRecord) -> int:
    parts = re.split(r"[./]", record.key)
    labels = [record.run] if record.run else parts[:-1]
    generic = {"eval", "test", "train", "val", "validation", "metrics", "summary"}
    if not record.run and all(p.lower() in generic for p in labels):
        return 0
    tokens = _tokens(row)
    words = re.findall(r"[a-z]+|\d+", row.lower())
    initials = "".join(w[0] if w.isalpha() else w for w in words)
    short = words[0][0] + "".join(words[1:]) if len(words) > 1 else ""
    rank = -1
    for label in labels:
        if norm(label) == norm(row):
            return 5
        if norm(label) in options:
            rank = max(rank, 4)
        other = _tokens(label)
        # Shared family names cannot override explicitly different model sizes.
        sizes = {t for t in tokens if re.fullmatch(r"\d+[bmk]", t)}
        logged_sizes = {t for t in other if re.fullmatch(r"\d+[bmk]", t)}
        if sizes and logged_sizes and sizes.isdisjoint(logged_sizes):
            continue
        if tokens and tokens == other:
            rank = max(rank, 4)
        elif tokens and tokens <= other:
            rank = max(rank, 3 if len(other - tokens) == 1 else 2)
        elif len(norm(label)) >= 3 and norm(label) in {short, initials}:
            rank = max(rank, 3)
        elif any(len(t) >= 4 and label.lower().startswith(t) for t in tokens & other) and (
            "_" in label or len({t for t in other if len(t) > 2}) == 1 or len(tokens & other) > 1
        ):
            rank = max(rank, 2)
        elif words and len(words[0]) >= 4:
            # Abbreviated run IDs often omit model versions and sizes.
            family = re.split(r"[\d\W_]", label.lower())[0]
            if family == words[0] and (len(other) == 1 or "_" in label):
                rank = max(rank, 1)
    return rank


def _column_rank(header: str, record: LogRecord, caption: str) -> float:
    group, _, leaf = header.rpartition(" / ")
    key = re.split(r"[./]", record.key)[-1]
    key = re.sub(r"\s*\[[^]]*\]\s*$", "", key)
    context = record.context
    dataset = context.get("set") or context.get("dataset") or context.get("split")
    heading = re.search(r"\bset\s+(\w+)", context.get("heading", ""), re.I)
    section = heading[1] if heading else ""
    if "minus" in _tokens(key) and "minus" not in _tokens(header):
        return 0
    target = re.search(r"\bset\s+(\w+)", header, re.I)
    if target or (group and (section or dataset) and len(leaf) == 1 and leaf.isupper()):
        wanted = target[1] if target else leaf
        sets = (section, context.get("set")) if section else (dataset,)
        if any(label and norm(label) not in {norm(wanted), "set" + norm(wanted)}
               for label in sets):
            return 0
        key_set = re.search(r"(?:^|[./_ ])set[ _-]*([a-z0-9]+)(?:$|[./_ ])", record.key, re.I)
        if key_set and norm(key_set[1]) != norm(wanted):
            return 0
        if not target or (group and target and target[0] in leaf):
            leaf = group
        elif not group:
            leaf = header[target.end():].strip()
            if not leaf:
                if metric(header) == metric(key):
                    return 5
                if metric(key) in _tokens(caption):
                    return 4
                return 3 if metric(key) == "accuracy" else 0
    method = context.get("method", "")
    if method and metric(key) in {"accuracy", "success", "score", "overall"}:
        if metric(leaf) and metric(leaf) == metric(method):
            return 5
        shared = _tokens(leaf) & _tokens(method)
        if shared:
            return 4 + len(shared) / len(_tokens(leaf))
    if metric(header) and metric(header) in {metric(record.key), metric(key)}:
        return 5
    if _tokens(header) & {"time", "latency", "sec", "s", "ms"}:
        if norm(key) in {"medians", "medianms", "means", "meanms", "seconds"}:
            return 3
    if metric(leaf) and metric(leaf) == metric(key):
        return 4
    if _tokens(leaf) & {"gib", "gb", "mb"} & _tokens(key):
        return 3
    labels = {t for t in _tokens(leaf) if t.isalpha() and len(t) > 1}
    if labels and labels <= _tokens(key):
        return 2
    score = similarity(leaf, key)
    return score if score >= .8 else 0


def candidates(row: str, header: str, caption: str, logs: list[LogRecord],
               aliases: Aliases | None = None, std: bool = False) -> list[LogRecord]:
    options = names(row, aliases)
    ranked = []
    for record in logs:
        if bool(re.search(r"(?:^|[./_ -])std$", record.key, re.I)) != std:
            continue
        rank = _row_rank(row, options, record)
        if rank < 0:
            continue
        score = _column_rank(header, record, caption)
        if not score:
            continue
        # Rank evidence for attribution, without discarding alternative runs.
        method = _tokens(record.context.get("method", ""))
        overlap = (len(_tokens(header) & method), len(_tokens(caption) & method))
        ranked.append(((score, overlap, rank), record))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [record for _, record in ranked]


def resolve(row: str, header: str, caption: str, logs: list[LogRecord],
            aliases: Aliases | None = None, std: bool = False) -> LogRecord | None:
    """Prose has no individual cell value to disambiguate conflicting runs."""
    matches = candidates(row, header, caption, logs, aliases, std)
    return matches[0] if len({r.value for r in matches}) == 1 else None


def scale(record: LogRecord, header: str, percent: bool = False,
          *, mean: LogRecord | None = None) -> Decimal:
    """Use the mean's units for both the mean and its deviation."""
    value = Decimal(str(record.value))
    reference = mean or record
    header = header.lower().replace("_", " ")
    as_percent = percent or "%" in header or "percent" in header
    if as_percent and abs(reference.value) <= 1 and not reference.is_percent:
        return value * 100
    key = reference.key.lower().replace("_", " ")
    if re.search(r"\b(ms|milliseconds?)\b", header) and re.search(r"\b(s|seconds?)\b", key):
        return value * 1000
    if re.search(r"\b(s|seconds?)\b", header) and re.search(r"\b(ms|milliseconds?)\b", key):
        return value / 1000
    return value


def display(value: Decimal, decimals: int, rounding: str = ROUND_HALF_UP) -> str:
    rounded = value.quantize(Decimal(1).scaleb(-decimals), rounding=rounding)
    return f"{rounded:.{max(0, decimals)}f}"


def _scaled(record: LogRecord, mean: LogRecord, header: str, paper: float,
            percent: bool) -> Decimal:
    tokens = _tokens(header)
    rate = bool(tokens & {
        "acc", "accuracy", "success", "sr", "precision", "recall", "f1", "auc",
        "iou", "map", "alone", "arbiter", "set", "score",
    }) and not tokens & {"loss", "time", "ms", "s", "gib", "gb", "mb"}
    inferred = rate and abs(paper) > 1 and abs(mean.value) <= 1
    value = scale(record, header, percent or inferred, mean=mean)
    if rate and 0 < abs(paper) < 1 and 1 < abs(mean.value) <= 100 and not (percent or "%" in header):
        return value / 100
    return value


def _matching_record(pool: list[LogRecord], scaled: list[Decimal], actual: Decimal,
                     digits: int, tolerance: Decimal) -> LogRecord | None:
    """Prefer a displayed match before using tolerance to resolve conflicting runs."""
    for record, raw in zip(pool, scaled):
        if any(actual == Decimal(display(raw, digits, mode))
               for mode in (ROUND_HALF_UP, ROUND_HALF_EVEN)):
            return record
    if len(set(scaled)) > 1:
        return next((r for r, v in zip(pool, scaled) if abs(actual - v) <= tolerance), None)
    return None


def match_table(table: Table, logs: list[LogRecord], rounding_tolerance: float = 1.0,
                aliases: Aliases | None = None, summary: TableSummary | None = None,
                details: list[TableMatch] | None = None) -> list[TableMismatch]:
    """Count each numeric cell once, including any displayed deviation."""
    summary = summary or TableSummary()
    issues = []
    for i, header in enumerate(table.headers[1:], 1):
        missing = []
        for row in table.rows:
            if len(row) <= i or row[i].value is None:
                continue
            name, cell = row[0].text, row[i]
            means = candidates(name, header, table.caption, logs, aliases)
            if not means:
                summary.skipped += 1
                missing.append((name, cell.location))
                continue
            before = len(issues)
            mean = means[0]
            for std, value, digits in [(False, cell.value, cell.decimals),
                                       (True, cell.std, cell.std_decimals)]:
                if value is None:
                    continue
                pool = candidates(name, header, table.caption, logs, aliases, True) if std else means
                if not pool:
                    continue
                actual = Decimal(str(value))
                scaled = [_scaled(r, mean if std else r, header, cell.value, cell.is_percent)
                          for r in pool]
                tolerance = Decimal(str(rounding_tolerance)).scaleb(-digits)
                hit = _matching_record(pool, scaled, actual, digits, tolerance)
                if hit:
                    if not std:
                        mean = hit
                    if details is not None:
                        details.append(TableMatch(
                            table_label=table.label, row=name, column=header, std=std,
                            log_source=hit.source, log_key=hit.key,
                            context={k: v for k, v in hit.context.items()
                                     if k in {"heading", "set", "split", "dataset", "task", "method", "depth"}},
                            candidate_count=len(pool)))
                    continue
                shown = display(actual, digits)
                if len(set(scaled)) > 1:
                    issues.append(TableMismatch(
                        kind="ambiguous_log_match", severity=Severity.info,
                        message=f"{name} {header} shows {shown}. None of {len(pool)} conflicting "
                                "log candidates matches.",
                        location=cell.location, table_label=table.label, row=name, column=header,
                        paper_value=shown, candidate_count=len(pool)))
                    break
                record = pool[0]
                expected = display(scaled[0], digits)
                drift = abs(actual - scaled[0]) <= tolerance
                exact = (len(pool) == 1 and norm(record.run or "") == norm(name) != ""
                         and norm(header) == norm(record.key) != "")
                confidence = "" if exact else " (low confidence)"
                issues.append(TableMismatch(
                    kind="rounding_drift" if drift else "value_mismatch",
                    severity=Severity.error if exact and not drift else Severity.warning,
                    message=f"{name} {header} ({record.key}) shows {shown}, expected {expected} "
                            f"from {record.source} (run {record.run or name}, raw {record.value})"
                            f"{confidence}.",
                    location=cell.location, table_label=table.label, row=name, column=header,
                    paper_value=shown, log_value=expected, log_source=record.source,
                    log_key=record.key, candidate_count=len(pool), tolerance=float(tolerance)))
            if len(issues) == before:
                summary.matched += 1
            elif len(issues) == before + 1 and issues[-1].kind == "ambiguous_log_match":
                summary.skipped += 1
                summary.ambiguous += 1
                continue
            else:
                summary.mismatched += 1
            summary.checked += 1
        if missing:
            issues.append(TableMismatch(
                kind="missing_in_logs", severity=Severity.info, table_label=table.label,
                column=header, location=missing[0][1],
                message=f"No log match for {header} across {', '.join(n for n, _ in missing)}."))
    return issues
