from pathlib import Path

import pytest

from preprint_lint.tables.logs import LogRecord, load_logs


@pytest.mark.parametrize(("suffix", "data"), [
    ("csv", "method,acc,loss\nA,0.8,2"),
    ("csv", "model,metric,value\nA,acc,0.8\nA,loss,2"),
    ("tsv", "run\tacc\tloss\nA\t0.8\t2"),
    ("md", "| Model | acc | loss |\n|:---|---:|---:|\n| A | .8 | 2 |"),
    ("jsonl", '{"run":"A","acc":0.8}\n{"run":"A","loss":2}'),
    ("log", "[eval] method=A acc=8e-1 loss=2"),
    ("txt", "method: A, acc: 0.8, loss: 2"),
])
def test_formats(tmp_path: Path, suffix: str, data: str) -> None:
    path = tmp_path / f"results.{suffix}"
    path.write_text(data, encoding="utf-8")
    assert load_logs(tmp_path) == [
        LogRecord(path.as_posix(), "A", "acc", .8, {}),
        LogRecord(path.as_posix(), "A", "loss", 2, {}),
    ]


@pytest.mark.parametrize(("data", "run", "key", "context"), [
    ('{"runs":[{"name":"A","summary":{"acc":0.8},"config":{"task":"x"}}]}',
     "A", "acc", {"task": "x"}),
    ('{"method":"A","split":"test","eval":{"acc":0.8}}', "A", "eval.acc", {"split":"test"}),
    ('[{"tag":"acc","step":10,"value":0.8},{"tag":"acc","step":2,"value":0.1}]',
     None, "acc", {}),
    ('{"eval/acc":[[100,10,0.8],[200,2,0.1]]}', None, "eval/acc", {}),
])
def test_json(tmp_path: Path, data: str, run: str | None, key: str, context: dict[str, str]) -> None:
    path = tmp_path / "export.json"
    path.write_text(data, encoding="utf-8")
    assert load_logs([path]) == [LogRecord(path.as_posix(), run, key, .8, context)]
