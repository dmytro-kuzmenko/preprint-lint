# preprint-lint — agent rules

Claim-to-Code Paper Auditor (CLI + custom MCP server) for ML/robotics papers.

Hard rules:
- Work only inside /workspace/projects/preprint-lint. Python 3.11+, managed with `uv` (`uv add`, `uv sync`, `uv run`).
- Strictly read-only on LaTeX/BibTeX inputs: never write to .tex/.bib files, never alter LaTeX styling, never rename BibTeX keys. Open inputs read-only; all outputs go only to explicit --output paths or stdout.
- Never add a git remote, never push, never create GitHub repos. Do not run `git commit` yourself; the operator commits after each step.
- Tests must be 100% offline and deterministic: no live network in pytest. Use dependency injection / httpx.MockTransport for Crossref, arXiv, Semantic Scholar.
- Shared schemas live in src/preprint_lint/schemas.py (Pydantic v2). Reuse them; don't fork them.
- Keep code typed, small modules, docstrings brief. Run `uv run pytest -q` before finishing each step and leave it green.
