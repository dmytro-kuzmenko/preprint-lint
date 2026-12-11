from preprint_lint.bib.citations import extract_citations, local_checks
from preprint_lint.bib.parser import load_bibliography
from preprint_lint.texsource import TexFile, load_paper


def test_local(sample_paper_dir):
    paper = load_paper(sample_paper_dir / "main.tex")
    cites = extract_citations(paper)
    assert len(cites) == 9
    assert {c.command for c in cites} == {
        "citep",
        "cite",
        "citet",
        "citealp",
        "citeauthor",
    }
    issues = local_checks(load_bibliography(paper), cites)
    assert {
        (i.key, i.location.line) for i in issues if i.kind == "undefined_citation"
    } == {("zhang2024moevla", 13)}
    assert {
        (i.key, i.location.line) for i in issues if i.kind == "unused_bib_entry"
    } == {("kingma2014adam", 54)}
    assert any(
        i.kind == "missing_doi"
        and i.key == "deng2009imagenet"
        and i.severity == "warning"
        for i in issues
    )


def test_forms(sample_paper_dir):
    paper = load_paper(sample_paper_dir / "main.tex")
    entries = load_bibliography(paper)
    names = [
        "cite",
        "citep",
        "citet",
        "citeauthor",
        "citealp",
        "citealt",
        "citeyear",
        "parencite",
        "textcite",
        "autocite",
        "nocite",
    ]
    raw = " ".join("\\" + n + "*[see][p. 2]{ X , y }" for n in names) + r"\nocite{*}"
    paper.files = [TexFile("m", raw, raw)]
    cites = extract_citations(paper)
    assert [(c.command, c.key) for c in cites[:-1]] == [
        (n, k) for n in names for k in ("X", "y")
    ]
    assert not any(
        i.kind in {"unused_bib_entry", "undefined_citation"}
        for i in local_checks(entries, cites[-1:])
    )
