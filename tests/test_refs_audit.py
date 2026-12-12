"""Fixture regressions and synthetic papers with virtual TeX sources."""

from collections.abc import Callable
from pathlib import Path

import pytest

from preprint_lint.refs import run_ref_audit
from preprint_lint.schemas import RefIssue

Audit = Callable[..., list[RefIssue]]


@pytest.fixture
def audit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Audit:
    sources: dict[Path, str] = {}
    read, exists = Path.read_text, Path.is_file

    def read_source(path: Path, **kwargs: str) -> str:
        return sources[path] if path in sources else read(path, **kwargs)

    iterdir = Path.iterdir
    monkeypatch.setattr(Path, "iterdir", lambda path: iter([
        *iterdir(path), *(p for p in sources if p.parent == path)
    ]))
    monkeypatch.setattr(Path, "read_text", read_source)
    monkeypatch.setattr(Path, "is_file", lambda path: path in sources or exists(path))

    def run(main: str, **children: str) -> list[RefIssue]:
        sources.clear()
        sources[tmp_path / "main.tex"] = main
        sources.update({tmp_path / f"{key}.tex": value for key, value in children.items()})
        return run_ref_audit(tmp_path, "main.tex")

    return run


def test_fixture_r01_to_r10(sample_paper_dir: Path) -> None:
    issues = run_ref_audit(sample_paper_dir, "main.tex")
    assert issues == run_ref_audit(sample_paper_dir, sample_paper_dir / "main.tex")
    assert [(i.location.file, i.location.line, i.kind, i.name, i.severity) for i in issues] == [
        ("main.tex", 21, "undefined_ref", "sec:failures", "error"),
        ("main.tex", 42, "float_not_referenced", "tab:config", "warning"),
        ("main.tex", 48, "duplicate_label", "sec:eval", "error"),
        ("main.tex", 51, "overleaf_hostile", "/home/user/fig.png", "warning"),
        ("main.tex", 52, "overleaf_hostile", r"figures\\plot.png", "warning"),
        ("main.tex", 53, "overleaf_hostile", "figures/task grid.png", "warning"),
        ("main.tex", 54, "missing_asset", "figures/rollout.png", "error"),
        ("main.tex", 55, "overleaf_hostile", "write18", "warning"),
        ("sections/method.tex", 1, "unused_label", "sec:routing", "info"),
        ("sections/method.tex", 2, "inconsistent_notation", "o_t", "warning"),
    ]
    assert "main.tex:17" in issues[2].message
    assert "main.tex:11" in issues[-1].message
    assert not {"tab:success", "fig:usage", "eq:gate", "commentOnly2025"} & {i.name for i in issues}


@pytest.mark.parametrize("cmd", "ref eqref autoref cref Cref pageref cpageref nameref vref".split())
@pytest.mark.parametrize("star", ["", "*"])
def test_reference_commands(audit: Audit, cmd: str, star: str) -> None:
    issues = audit(rf"\{cmd}{star}{{a, b, missing}}\label{{a}}\label{{b}} % \ref{{ignored}}")
    assert [(i.kind, i.name) for i in issues] == [("undefined_ref", "missing")]


def test_range_and_order(audit: Audit) -> None:
    issues = audit(r"""\crefrange*{second}{first}\ref{second}
\input{part}
\begin{figure*}\caption{B}\label{second}\end{figure*}
Table 3 and Fig.~2.
\crefrange{first}{unknown}\label{unused}""",
                   part=r"\begin{figure}\label{first}\caption{A}\end{figure}")
    assert [(i.kind, i.name, i.severity, i.location.line) for i in issues] == [
        ("numbering_gap", "second", "warning", 1),
        ("numbering_gap", "Table 3", "info", 4),
        ("numbering_gap", "Fig.~2", "info", 4),
        ("undefined_ref", "unknown", "error", 5),
        ("unused_label", "unused", "info", 5),
        ("numbering_gap", "first", "warning", 1),
    ]
    assert issues[-1].location.file == "part.tex"


def test_notation(audit: Audit) -> None:
    issues = audit(r"$x_i + y_j + z$ \input{part}",
                   part=r"$\hat{x}_{i} + \vec{y}_k + \mathbf{z} + \bm{z}$")
    assert [(i.name, i.severity, i.location.file) for i in issues] == [
        ("x_i", "warning", "part.tex"), ("z", "warning", "part.tex")
    ]
    assert not audit(r"$x + \hat{x}$")
    assert len(audit(r"\section{A}$x$\section{B}$\vec{x}$")) == 1


def test_macros(audit: Audit) -> None:
    issues = audit(r"""\newcommand{\foo}{A}
\newcommand*\foo{B}
\newcommand{\barley}{C}\foo""")
    assert [(i.name, i.severity, i.location.line) for i in issues] == [
        (r"\foo", "info", 2), (r"\barley", "info", 3)
    ]


def test_assets_and_shell_escape(audit: Audit, tmp_path: Path) -> None:
    (tmp_path / "plots").mkdir()
    (tmp_path / "plots/chart.pdf").touch()
    issues = audit(r"""\graphicspath{{other/}{plots/}}
\includegraphics*[width=2cm]{chart}
\includegraphics{Chart}
\usepackage[opt]{minted, svg,pythontex}
\write18{ignored} % \write18{ignored}
\input{a b}\include{c d}
\includegraphics{C:\plots\chart.pdf}""", **{"a b": "", "c d": ""})
    assert all(i.kind == "overleaf_hostile" for i in issues)
    assert [i.name for i in issues] == [
        "Chart", "minted", "svg", "pythontex", "write18", "a b", "c d", r"C:\plots\chart.pdf"
    ]
    assert "case mismatch" in issues[0].message


def test_equation_labels_are_not_symbols(audit: Audit) -> None:
    issues = audit(r"""\section{A}\begin{equation}\label{x}y=1\end{equation}
\section{B}$\vec{x}+\vec{y}$\ref{x}""")
    assert [i.name for i in issues] == ["y"]
    assert r"\vec{y}" in issues[0].message
