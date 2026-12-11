# preprint-lint

A read-only auditor for claims, citations and references in ML and robotics papers.
This scaffold includes shared schemas, a sample paper and a version command.
Checkers and MCP integration are planned.

Run `uv sync`, then `uv run preprint-lint version`. Run the offline tests with
`uv run pytest -q`. The sample paper contains intentional errors listed in
[DEFECTS.md](tests/fixtures/sample_paper/DEFECTS.md).
