import csv
import json
from pathlib import Path

from conftest import file_hashes


def test_paper_sources(sample_paper_dir: Path) -> None:
    assert file_hashes(sample_paper_dir) == {
        "main.tex": "1e8eff04fe043dfe2c0d91e4402a3c9b80bb44a2cc6bb63c471e25f7da7d3365",
        "sections/method.tex": "bf020ad4bfbda85feec784b7ab32aeddf3c95ac33a013bafddeb366a91f41753",
        "refs.bib": "d994d7540d80eda3df2ddfedfeaad5023d6ec93946a9f77a483584964f9451b0",
    }
    assert (sample_paper_dir / "DEFECTS.md").is_file()
    figures = sample_paper_dir / "figures"
    for name in ("plot.png", "task grid.png"):
        assert (figures / name).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert not (figures / "rollout.png").exists()


def test_log_exports_agree(sample_paper_dir: Path) -> None:
    logs = sample_paper_dir / "logs"
    with (logs / "results.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert [row["method"] for row in rows] == ["Dense", "Shared", "Ours"]
    runs = json.loads((logs / "metrics.json").read_text(encoding="utf-8"))["runs"]
    assert [run["name"] for run in runs] == [row["method"] for row in rows]
    assert rows == [
        {key: str(value) for key, value in run["summary"].items()} for run in runs
    ]
    assert (logs / "eval_stdout.log").read_text(encoding="utf-8").splitlines() == [
        "[eval] " + " ".join(f"{key}={value}" for key, value in row.items())
        for row in rows
    ]
