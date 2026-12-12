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


def test_grouped_logs(tmp_path):
    from preprint_lint.schemas import TableSummary
    from preprint_lint.tables.logs import load_logs

    paper = source(r"""\begin{tabular}{lrrrr}
 & \multicolumn{2}{c}{Set A} & \multicolumn{2}{c}{Set B} \\
\cmidrule(lr){2-3}\cmidrule(lr){4-5}
Method & Acc & Gain & Acc & Gain \\
Orion3-VL-5B & \textbf{82.0} & $+2.6$\rlap{$^*$} & \underline{71.0} & -- \\
Nova & \multicolumn{2}{c}{--} & 60 & +4 \\
\multicolumn{5}{l}{\footnotesize Additional details} \\
\end{tabular}""")
    data, = extract_tables(paper)
    assert len(data.rows) == 2 and data.headers[1] == "Set A / Acc"
    assert data.rows[0][2].value == 2.6
    logs = tmp_path / "runs.md"
    logs.write_text("""## Set A
| Engine | Accuracy | Gain |
|---|---|---|
| Orion3 VL 5B | **0.82** | +2.6 |

## Set B
| Engine | Accuracy | Gain |
|---|---|---|
| Orion3 VL 5B | 74.0% [70%, 78%] | -- |
| Nova | 60 | 4 |
""", encoding="utf-8")
    summary = TableSummary()
    issue, = match_table(data, load_logs(logs), summary=summary)
    assert (issue.kind, issue.column, issue.log_value) == ("value_mismatch", "Set B / Acc", "74.0")
    assert summary == TableSummary(checked=5, matched=4, mismatched=1)


def test_nested_units(tmp_path):
    from preprint_lint.tables.logs import load_logs

    path = tmp_path / "timing.json"
    path.write_text('{"benchmark":{"orion_run1":{"median_s":1.8,"min_s":1,"peak_gpu_gib":4}}}', encoding="utf-8")
    data, = extract_tables(source(r"""\begin{tabular}{lrr}
Model & Time, s & GiB \\
Orion3-VL-5B & 1.8 & 6 \\
\end{tabular}"""))
    issue, = match_table(data, load_logs(path))
    assert issue.kind == "value_mismatch" and issue.column == "GiB"


def test_ambiguous_values():
    logs = [record("acc", .81), record("acc", .75)]
    assert not match_table(table("Acc", "81"), logs)
    assert not match_table(table("Acc", "82"), logs, rounding_tolerance=1)
    issue, = match_table(table("Acc", "84"), logs)
    assert issue.kind == "ambiguous_log_match" and issue.severity == "info"
    assert not match_table(table("Acc", "0.81"), [record("acc", 81)])


@pytest.mark.parametrize("row,run", [
    ("Vision Tiny 2 S", "RGB Vision Large 2 S"),
    ("Orion-VL-5B", "Orion-VL-9B"),
])
def test_conflicting_model_labels(row, run):
    data = table("Acc", "84")
    data.rows[0][0].text = row
    issue, = match_table(data, [record("Accuracy", 84, run)])
    assert issue.kind == "missing_in_logs"


def test_explicit_small_percentage(tmp_path):
    from preprint_lint.tables.logs import load_logs

    log = tmp_path / "small.md"
    log.write_text("| Model | Acc |\n|---|---|\n| A | 0.8% |", encoding="utf-8")
    assert not match_table(table(r"Accuracy (\%)", "0.8"), load_logs(log))


def test_sectioned_methods(tmp_path: Path) -> None:
    from preprint_lint.schemas import TableSummary
    from preprint_lint.tables.logs import load_logs

    data, = extract_tables(source(r"""\begin{tabular}{lrr}
 & \multicolumn{1}{c}{Set A} & \multicolumn{1}{c}{Set B} \\
Model & Arbiter & Arbiter \\
Orion & 90.8 & 91.4 \\
\end{tabular}"""))
    path = tmp_path / "report.md"
    path.write_text("""## Set A
### Results
| VLM | depth | method | accuracy [95% CI] |
|---|---|---|---|
| Orion | small | margin arbiter | 90.5 |
| Orion | large | failure-signal arbiter | 90.8 |
## Set B
| VLM | depth | method | accuracy [95% CI] |
|---|---|---|---|
| Orion | large | failure-signal arbiter | 91.4 |
""", encoding="utf-8")
    logs = load_logs(path)
    details = []
    assert not match_table(data, logs, details=details)
    assert [m.candidate_count for m in details] == [2, 1]
    assert details[0].context["depth"] == "large"
    data.rows[0][1].value = 91.4
    summary = TableSummary()
    issue, = match_table(data, logs, summary=summary)
    assert (issue.kind, issue.severity, issue.candidate_count) == ("ambiguous_log_match", "info", 2)
    assert summary == TableSummary(checked=1, matched=1, skipped=1, ambiguous=1)


def test_timing_candidates(tmp_path: Path) -> None:
    from preprint_lint.tables.logs import load_logs

    path = tmp_path / "timings.json"
    path.write_text('{"combined":{"nova":{"mean_s":5.31}},"alone":{"nova_s1":{"median_s":6.2}}}', encoding="utf-8")
    data = table("Time (s)", "6.2")
    data.rows[0][0].text = "Nova"
    details = []
    logs = load_logs(path)
    assert not match_table(data, logs, details=details)
    match, = details
    assert (match.log_source, match.log_key, match.candidate_count) == (
        path.as_posix(), "alone.nova_s1.median_s", 2)
    issue, = match_table(data, logs[:1])
    assert issue.severity == "warning" and "low confidence" in issue.message


def test_confidence() -> None:
    data = table("Accuracy", "80")
    exact = record("accuracy", 90)
    issue, = match_table(data, [exact])
    assert issue.severity == "error"
    for logs in ([exact, exact], [record("acc", 90)], [record("accuracy", 90, "Alias")]):
        issue, = match_table(data, logs, aliases={"A": "Alias"})
        assert issue.severity == "warning" and "low confidence" in issue.message


@pytest.mark.parametrize("paper,raw", [("7.1", 7.05), ("2.3", 2.25), ("2.2", 2.25)])
def test_decimal_ties(paper: str, raw: float) -> None:
    assert not match_table(table("Loss", paper), [record("loss", raw)], rounding_tolerance=0)


@pytest.mark.parametrize("marker", [r"$^\dagger$", r"$^\ddagger$", "$^*$",
                                    r"\textsuperscript{a}", r"\dag", r"\ddag"])
def test_reference_marker(marker: str) -> None:
    text = r"""\begin{table}
\begin{tabular}{lr}
Model & Accuracy \\
Local & \textbf{90.8} \\
RemoteMARK & 95 \\
Oracle & 99 \\
Upper bound & 100 \\
Other & -- \\
\end{tabular}
MARK Off-device reference.
\end{table}""".replace("MARK", marker)
    data, = extract_tables(source(text))
    assert not check_bold(data)
    other, = extract_tables(source(text.replace("Off-device reference", "Additional training")))
    assert check_bold(other)[0].row == "Local"
