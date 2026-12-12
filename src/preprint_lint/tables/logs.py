"""Read local metric exports without contacting experiment trackers."""
import csv
import io
import json
import math
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

EXTENSIONS = {".csv", ".tsv", ".json", ".jsonl", ".md", ".log", ".txt"}
IDENTITY = ("model", "method", "run", "name")
CONTEXT = {"set", "split", "task", "dataset"}
Paths = str | Path | Iterable[str | Path]


@dataclass
class LogRecord:
    source: str
    run: str | None
    key: str
    value: float
    context: dict[str, str]
    is_percent: bool = False


def _number(value: object) -> float | None:
    try:
        result = float(str(value).strip().rstrip("%").replace("−", "-"))
        return result if math.isfinite(result) else None
    except ValueError:
        return None


def _row(source: str, data: dict[str, Any], prefix: str = "",
         run: str | None = None, context: dict[str, str] | None = None) -> Iterator[LogRecord]:
    fields = {k.lower(): v for k, v in data.items()}
    metric = next((fields[k] for k in ("key", "metric", "tag") if k in fields), None)
    if "value" in fields and not metric and "name" in fields and any(k in fields for k in IDENTITY[:-1]):
        metric = fields["name"]
    run = next((str(fields[k]) for k in IDENTITY
                if isinstance(fields.get(k), (str, int, float))), run)
    ctx = dict(context or {})
    metrics = {}
    for key, value in data.items():
        name = key.lower()
        if name in IDENTITY and str(value) != run:
            ctx[name] = str(value)
        if name in IDENTITY or isinstance(value, (dict, list)) or value is None:
            continue
        if metric and name in ("metric", "key", "tag", "step"):
            continue
        number = _number(value)
        if name in CONTEXT or number is None:
            ctx[name] = str(value)
        else:
            label = str(metric) if metric and name == "value" else key
            if metric and name == "std":
                label = f"{metric}_std"
            metrics[label] = (number, str(value).strip().endswith("%"))
    for key, (number, percent) in metrics.items():
        yield LogRecord(source, run, prefix + key, number, ctx, percent)
    for key, value in data.items():
        if isinstance(value, (dict, list)):
            yield from _json(source, value, prefix + key + ".", run, ctx)


def _json(source: str, data: Any, prefix: str = "", run: str | None = None,
          context: dict[str, str] | None = None) -> Iterator[LogRecord]:
    if isinstance(data, dict):
        if isinstance(data.get("runs"), list):
            for item in data["runs"]:
                if not isinstance(item, dict):
                    continue
                if not isinstance(item.get("summary"), dict):
                    yield from _row(source, item, prefix, run, context)
                    continue
                config = {k: str(v) for k, v in (item.get("config") or {}).items()}
                yield from _row(source, item["summary"], run=item.get("name"), context=config)
        else:
            yield from _row(source, data, prefix, run, context)
    elif isinstance(data, list) and data:
        if all(isinstance(x, list) and len(x) == 3 for x in data):
            last = max(data, key=lambda x: _number(x[1]) or 0)
            number = _number(last[2])
            if number is not None:
                yield LogRecord(source, run, prefix.rstrip("."), number, context or {})
            return
        latest = {}
        for i, item in enumerate(data):
            if isinstance(item, dict) and {"tag", "step", "value"} <= item.keys():
                key = tuple(str(item.get(k)) for k in ("tag", *IDENTITY, "split", "dataset", "task"))
                step = _number(item["step"])
                if step is not None and (key not in latest or step >= float(latest[key]["step"])):
                    item = {**item, "step": step}
                    latest[key] = item
            elif isinstance(item, (list, dict)):
                yield from _json(source, item, prefix, run, context)
            elif (number := _number(item)) is not None:
                yield LogRecord(source, run, prefix + str(i), number, context or {})
        for item in latest.values():
            yield from _row(source, item, prefix, run, context)


def _read(path: Path) -> Iterator[LogRecord]:
    source = path.as_posix()
    text = path.read_text(encoding="utf-8-sig").strip()
    if not text:
        return
    lines = text.splitlines()
    if text.startswith(("{", "[")):
        try:
            data = json.loads(text)
        except ValueError:
            try:
                data = [json.loads(line) for line in lines if line.strip()]
            except ValueError:
                data = None
        if data is not None:
            yield from _json(source, data)
            return
    if any("|" in line and re.fullmatch(r"[|:\s-]+", line) for line in lines):
        headers = []
        headings: dict[int, str] = {}
        for i, line in enumerate(lines):
            if title := re.match(r"\s*(#+)\s*(.*)", line):
                level = len(title[1])
                headings = {n: text for n, text in headings.items() if n < level}
                headings[level] = title[2].strip("# ")
                headers = []
            elif "|" not in line:
                headers = []
            elif i and re.fullmatch(r"[|:\s-]+", line):
                headers = [x.strip() for x in lines[i-1].strip().strip("|").split("|")]
            elif headers:
                values = [x.strip() for x in line.strip().strip("|").split("|")]
                values = [re.sub(r"\s*\[[^]]+\].*$", "", v.strip("*\x60 ")) for v in values]
                heading = " / ".join(reversed(headings.values()))
                context = {"heading": heading} if heading else {}
                data = dict(zip(headers, values))
                if headers[0].lower() not in {*IDENTITY, *CONTEXT}:
                    data.pop(headers[0])
                    data = {"model": values[0], **data}
                yield from _row(source, data, context=context)
        return
    if ("\t" in lines[0] or "," in lines[0]) and not re.search(r"=|:\s+", lines[0]):
        delimiter = "\t" if "\t" in lines[0] else ","
        for row in csv.DictReader(io.StringIO(text), delimiter=delimiter, skipinitialspace=True):
            yield from _row(source, {k.strip(): v.strip() for k, v in row.items() if k and v})
        return
    for line in lines:
        pairs = re.findall(r"([\w./-]+)\s*[:=]\s*([^\s,;]+)", line)
        yield from _row(source, dict(pairs))


def log_files(paths_or_dirs: Paths) -> Iterator[Path]:
    """Read local metric files or recursively scan export directories."""
    paths = [paths_or_dirs] if isinstance(paths_or_dirs, (str, Path)) else paths_or_dirs
    for path in map(Path, paths):
        files = sorted(path.rglob("*")) if path.is_dir() else [path]
        for file in files:
            if file.is_file() and (file == path or file.suffix.lower() in EXTENSIONS):
                yield file


def load_logs(paths_or_dirs: Paths) -> list[LogRecord]:
    """Collect records in input order."""
    return [record for file in log_files(paths_or_dirs) for record in _read(file)]
