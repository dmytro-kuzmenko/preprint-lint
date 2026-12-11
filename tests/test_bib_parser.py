from pathlib import Path

from preprint_lint.bib.citations import local_checks
from preprint_lint.bib.parser import load_bibliography, normalize_title
from preprint_lint.texsource import load_paper


def test_fixture(sample_paper_dir):
    entries = load_bibliography(load_paper(sample_paper_dir / "main.tex"))
    assert len(entries) == 9 and entries[-1].line == 54
    assert entries[1].title.startswith("{RT-2}")
    assert normalize_title(entries[1].title).startswith("rt 2 vision")


def test_duplicates(tmp_path, monkeypatch):
    files = {
        "main.tex": r"\bibliography{a,b}\addbibresource[foo]{c.bib}",
        "a.bib": "@misc{A:X, TITLE={One}}\n@misc{A:X, title={Two}}",
        "b.bib": "@misc{a:x, title={Three}}",
        "c.bib": "@misc{A:X, title={Four}}",
    }
    monkeypatch.setattr(Path, "read_text", lambda path, encoding: files[path.name])
    entries = load_bibliography(load_paper(tmp_path / "main.tex"))
    assert [e.key for e in entries] == ["A:X", "A:X", "a:x", "A:X"]
    assert entries[0].fields["title"] == "One"
    duplicates = [i for i in local_checks(entries, []) if i.kind == "duplicate_bib_key"]
    assert [(i.location.file, i.location.line) for i in duplicates] == [
        ("a.bib", 2),
        ("c.bib", 1),
    ]
