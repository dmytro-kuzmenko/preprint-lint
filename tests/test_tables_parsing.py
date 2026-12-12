from pathlib import Path

import pytest

from preprint_lint.schemas import SourceLocation
from preprint_lint.tables.latex_tables import direction, extract_tables, parse_cell
from preprint_lint.texsource import PaperSource, TexFile, strip_comments


@pytest.mark.parametrize("raw", [
    r"\textbf{−1.20e-2} $\pm$ 3e-4", r"$\mathbf{-0.0120} ± .0003$",
    r"{\bf -.0120} +- 0.0003", r"{\bfseries -0.0120 \pm 0.0003}",
])
def test_numeric_cell(raw: str) -> None:
    cell = parse_cell(raw, SourceLocation(file="memory"))
    assert cell.bold
    assert (cell.value, cell.std, cell.decimals, cell.std_decimals) == (-.012, .0003, 4, 4)


def test_grouped_table() -> None:
    text = r"""\begin{table*}\caption{Demo}\label{tab:demo}
\begin{tabular}{lrr}
\toprule[1pt]
\multirow{2}{*}{Model} & \multicolumn{2}{>{\bfseries}c}{Test}\\[2pt]
\cmidrule(lr){2-3}
 & Acc (\%) $\uparrow$ & Loss $\downarrow$ \\
\midrule
\multirow[t]{2}{*}{R\&D} & 87.3$^\dagger$ & \underline{−3}\\
\addlinespace
{42} & 88\% & 1.2e+2 \\
\bottomrule
\end{tabular}\end{table*}"""
    paper = PaperSource(Path("."), [TexFile("memory", text, strip_comments(text))])
    table, = extract_tables(paper)
    assert (table.caption, table.label, table.column_spec) == ("Demo", "tab:demo", "lrr")
    assert table.headers == ["Model", "Test / Acc (%) ↑", "Test / Loss ↓"]
    first, second = table.rows
    assert first[0].text == "R&D"
    assert first[1].value == 87.3 and first[1].location.line == 8
    assert first[2].underline and first[2].value == -3
    assert second[0].text == "42" and second[1].is_percent
    assert second[2].value == 120 and second[2].decimals == -1


@pytest.mark.parametrize(("header", "expected"), [
    ("Acc.", "max"), ("success_rate", "max"), ("latency_ms", "min"),
    ("Error", "min"), ("Size", "unknown"), (r"Loss $\uparrow$", "max"),
    (r"Accuracy \downarrow", "min"), ("Cost (higher is better)", "max"),
])
def test_direction(header: str, expected: str) -> None:
    assert direction(header) == expected


@pytest.mark.parametrize("header, expected", [
    ("Set A / Hard", "max"), ("Set B / Time, s", "min"), ("GiB", "min"),
    ("Arbiter", "max"), ("Alone", "max"), ("Mean error", "min"),
    ("Overall F1", "max"), ("Timestamp", "unknown"), ("params", "min"),
])
def test_implicit_direction(header, expected):
    assert direction(header) == expected
