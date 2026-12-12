from pathlib import Path

import pytest

from preprint_lint.tables.bold import check_bold
from preprint_lint.tables.latex_tables import Table, extract_tables
from preprint_lint.tables.logs import LogRecord
from preprint_lint.tables.matcher import match_table
from preprint_lint.tables.prose import check_prose
from preprint_lint.texsource import PaperSource, TexFile, strip_comments


def source(text: str) -> PaperSource:
    return PaperSource(Path("."), [TexFile("memory", text, strip_comments(text))])


def table(header: str, *values: str) -> Table:
    rows = [f"Method & {header}", *(f"{name} & {v}" for name, v in zip("ABC", values))]
    text = r"\begin{tabular}{lr}" + r"\\".join(rows) + r"\end{tabular}"
    result, = extract_tables(source(text))
    return result


def record(key: str, value: float, run: str = "A") -> LogRecord:
    return LogRecord("export", run, key, value, {})


@pytest.mark.parametrize(("header", "cell", "key", "value"), [
    ("Accuracy", "0.823", "acc", .8234),
    (r"Success (\%)", "82.3", "success_rate", .8234),
    ("Success", r"82.3\%", "success_rate", .8234),
    ("Latency (ms)", "18", "latency_s", .018),
    ("Latency (s)", ".018", "latency_ms", 18),
    ("Loss", "1.2e2", "loss", 123),
])
def test_exact(header: str, cell: str, key: str, value: float) -> None:
    assert not match_table(table(header, cell), [record(key, value)])


def test_tolerance() -> None:
    data = table("Loss", "1.3")
    logs = [record("loss", 1.24)]
    issue, = match_table(data, logs)
    assert (issue.kind, issue.tolerance, issue.log_value) == ("rounding_drift", .1, "1.2")
    strict, = match_table(data, logs, rounding_tolerance=.5)
    assert (strict.kind, strict.severity) == ("value_mismatch", "error")


def test_tensorboard_tag() -> None:
    logs = [LogRecord("export", None, "eval/acc", .8, {})]
    assert not match_table(table("Accuracy", ".8"), logs)


@pytest.mark.parametrize(("mean", "std"), [(.8, .005), (80, .5)])
def test_std(mean: float, std: float) -> None:
    data = table(r"Accuracy (\%)", "80.0 ± 0.21")
    issue, = match_table(data, [record("acc", mean), record("acc_std", std)])
    assert (issue.kind, issue.paper_value, issue.log_value) == ("value_mismatch", "0.21", "0.50")


def test_missing_and_alias() -> None:
    logs = [record("loss", 2, "Baseline")]
    issue, = match_table(table("Loss", "2", "3"), logs)
    assert issue.kind == "missing_in_logs" and "A, B" in issue.message
    assert not match_table(table("Loss", "2"), logs, aliases={"A": "Baseline"})


def test_bold() -> None:
    assert not check_bold(table("Loss", r"\textbf{1}", "1", "2"))
    skip, = check_bold(table("Size", r"\textbf{1}", "2"))
    assert skip.severity == "info" and "unknown" in skip.message
    wrong, = check_bold(table("Acc", r"\textbf{1}", r"\textbf{2}"))
    assert wrong.row == "A" and wrong.kind == "bold_not_best"


def test_claims() -> None:
    paper = source(r"""A achieves 81\% accuracy.
A improves accuracy by 10 points over B.
A reduces latency by 50\% over B.
A yields 3x speedup over B.
% A achieves 90\% accuracy.
$A achieves 90\% accuracy.$
A improves accuracy by 2 points.""")
    tables = [table("Accuracy", ".8", ".7"), table("Latency (ms)", "10", "20")]
    issues = check_prose(paper, tables, [])
    assert [(i.location.line, i.paper_value, i.log_value) for i in issues] == [
        (1, "81", "80"), (4, "3", "2"),
    ]


def test_small_percent_claim() -> None:
    paper = source(r"A achieves 0.8\% accuracy.")
    tables = [table(r"Accuracy (\%)", "0.8")]
    assert not check_prose(paper, tables, [])
    assert not check_prose(paper, tables, [record("acc", .008)])
