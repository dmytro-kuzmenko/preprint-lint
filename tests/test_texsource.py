from pathlib import Path

from preprint_lint.texsource import TexFile, iter_commands, load_paper, strip_comments


def test_strip():
    raw = r"""ok \% yes % hidden
\begin{comment}
\end{table} hidden
\end{comment}
\iffalse hidden \iftrue hidden \fi hidden \fi visible
x \\% hidden
"""
    clean = strip_comments(raw)
    assert len(raw) == len(clean)
    assert "hidden" not in clean and "visible" in clean and r"\% yes" in clean
    loc = TexFile("x", raw, clean).location(clean.index("visible"))
    assert loc.line == 5 and loc.snippet[loc.column - 1 :] == "visible"


def test_commands():
    text = r"x \cref*[a{]}][[b]]{foo{bar}}"
    assert list(iter_commands(text, {"cref"})) == [
        ("cref", ["a{]}", "[b]"], "foo{bar}", 2)
    ]


def test_traverse(tmp_path, monkeypatch):
    files = {
        "m.tex": r"\include{a}\input{absent}",
        "a.tex": r"\subfile{b.tex}",
        "b.tex": r"\input{m}",
    }

    def read(path, encoding):
        if path.name not in files:
            raise FileNotFoundError
        return files[path.name]

    monkeypatch.setattr(Path, "read_text", read)
    paper = load_paper(tmp_path / "m.tex")
    assert [f.path_rel for f in paper.files] == list(files)
    assert paper.missing == ["absent.tex"] and paper.cycles == ["m.tex"]
