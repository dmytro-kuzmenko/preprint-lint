# preprint-lint

Audit an ML or robotics paper before submission. The CLI and MCP server compare
LaTeX claims with local experiment logs, check bibliography records, and find
broken references and portability problems.

The auditor reads LaTeX and BibTeX without compiling the paper, running shell
escapes, editing styles, or renaming keys. Reports go to stdout or an explicit
output path. The MCP server returns the report to the caller. Both interfaces
reject source extensions (.tex, .bib, .bbl, .sty, .cls), including symlink
targets, and protect scanned inputs. Online bibliography checks also maintain
a local SQLite cache.

## Install

Requires Python 3.11 or newer.

From PyPI:

```sh
pip install preprint-lint
uv tool install preprint-lint
uvx preprint-lint audit paper/ --offline
pipx install preprint-lint
```

From GitHub:

```sh
uv tool install git+https://github.com/dmytro-kuzmenko/preprint-lint.git
pip install git+https://github.com/dmytro-kuzmenko/preprint-lint.git
```

From a checkout, run these commands with uv.

```sh
uv sync
uv run preprint-lint --version
uv run preprint-lint audit tests/fixtures/sample_paper --offline
```

The sample deliberately exits with status 1. To install both commands on
your PATH from the local checkout, use `uv tool install .` or `pipx install .`.

## CLI

```sh
preprint-lint audit paper/ --offline --format html --output report.html
preprint-lint bib paper/main.tex --sources crossref,arxiv,dblp,semantic_scholar,openalex
preprint-lint tables paper/ --logs exports/results.csv --logs runs/ --tolerance 1
preprint-lint refs paper/ --main submission.tex --fail-on warning
preprint-lint mcp
preprint-lint version
preprint-lint --version
```

`audit` runs all three checks. Each individual checker returns the same
report structure with the other categories empty. The CLI prints a short
count table to stderr so stdout can be piped to other tools.

| Option | Meaning |
| --- | --- |
| `PAPER` | Main .tex file or paper directory. A directory selects main.tex, then falls back to a unique file containing an uncommented `\documentclass`. |
| `--main PATH` | Select the main file relative to the paper directory. |
| `--format FORMAT` | markdown (default), standalone html, sarif 2.1.0, or native json. |
| `--output PATH` | Write the report to a file instead of stdout. Existing reports are replaced. |
| `--offline` | Skip all metadata requests. The CLI enables lookups by default for audit and bib. |
| `--cache-dir DIR` | Store bibliography HTTP results here. Defaults to .preprint-lint-cache in the working directory. |
| `--fail-on LEVEL` | error (default), warning (includes errors), or never. |
| `--sources LIST` | Comma-separated bibliography services for bib or audit. Defaults to all five shown above. |
| `--strict-doi` | Warn about every entry without a DOI in bib or audit. |
| `--logs PATH` | Repeat for local files or directories for tables or audit. Defaults to the paper's logs/ directory. Explicit paths are relative to the working directory. |
| `--tolerance N` | For tables or audit, classify differences within N units of the last displayed digit as rounding drift. Defaults to 1.0. |

Exit status 0 means the failure threshold was clear, 1 means findings reached
the threshold, and 2 signals a usage error. Informational findings never fail
the command. Python callers can pass an aware datetime as `generated_at` to
`preprint_lint.audit.run_full_audit` for reproducible JSON and wrap the call
in `with readonly_guard(root):` to detect source changes using SHA-256.

## Checks and limitations

- `bib` finds undefined citations, unused entries, duplicate keys and missing
  DOIs locally. Checking years, venues, unmatched entries and titles requires
  online metadata from Crossref, arXiv, DBLP, Semantic Scholar or OpenAlex. Online
  requests may send identifiers and titles to those services. An offline
  pass cannot establish that a publication exists. If no service answers,
  the finding is `lookup_failed`. A successful lookup with no matching work
  can produce `unmatched_entry`.
  By default a missing DOI is a warning for journal articles and informational
  for proceedings papers and collection chapters. Entries with arXiv IDs,
  software, model cards, manuals, technical reports, online and miscellaneous
  entries are exempt. Use `--strict-doi` to include them as warnings.
- `tables` checks numeric cells, reported deviations, rounding, bolded best
  scores, missing log matches and supported prose comparisons. For example,
  0.8734 displays as 87.3% to one decimal place. The gain over 0.8234 is
  5.0 percentage points. Multi-row headers combine column groups and metrics
  such as `Set A / Acc`. For bold checks, explicit arrows take priority.
  Otherwise metric names and units indicate direction. Accuracy and F1 favor
  higher values, while time, memory and loss favor lower values. An unknown
  direction skips the bold check.
- `refs` checks undefined, duplicate and unused labels, unreferenced floats,
  notation consistency, missing assets, nonportable paths and shell escape
  requests. The parser follows literal includes. Macro-generated content
  may require manual review.

Log directories are scanned recursively for CSV, TSV, JSON, JSONL, Markdown
tables (.md), and key=value or key: value text (.log, .txt). JSON can include
nested metrics, W&B-style run summaries and TensorBoard scalar exports.
Use a method, run, model or name field to identify a row. Include split,
task or dataset when needed to disambiguate results. Markdown tables can
use a model name in the first column and identify a set in the heading or
a separate column. Matching uses normalized labels, model abbreviations and
unit hints. Review fuzzy matches, especially for similar model versions.

Markdown and JSON (`summary.table_cells`) count numeric cells. Checked cells
are split into matched and mismatched, including rounding drift in mismatches.
A mean and its deviation count as one cell. Missing or ambiguous log matches
are skipped. The ambiguous count is included in skipped. Placeholders are excluded.
JSON `table_matches` records the selected source, key, context and candidate count.
Both half-up and half-even rounding are accepted. When conflicting runs remain,
a candidate within tolerance also resolves the cell. Only a unique exact row
and column match can produce a value mismatch error. Fuzzy matches and repeated
values produce low-confidence warnings when they disagree with the paper.

```csv
method,split,success_rate,success_std,latency_ms
Dense,libero_spatial,0.8234,0.014,18.0
Ours,libero_spatial,0.8734,0.012,12.0
```

## GitHub Actions

This example assumes the paper is at the repository root and a local
checkout of this tool is available at tools/preprint-lint. The upload step
runs even when the audit reports errors. Enable code scanning for the repository.

```yaml
name: Paper audit
on: [push, pull_request]
permissions:
  contents: read
  security-events: write
jobs:
  audit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v6
      - run: uv run --project tools/preprint-lint preprint-lint audit . --offline --format sarif --output paper.sarif
      - uses: github/codeql-action/upload-sarif@v4
        if: always() && hashFiles('paper.sarif') != ''
        with:
          sarif_file: paper.sarif
```

## MCP over stdio

Run `preprint-lint mcp` or `preprint-lint-mcp`. Use absolute paper and log
paths when the client's working directory is uncertain. Replace
`/absolute/path/preprint-lint` below with the checkout path.

- `audit_bibtex`, `audit_tables_vs_logs` and `audit_latex_refs` return
  `issues` and `summary` as structured data.
- `generate_audit_report` returns `format`, `content`, `summary` and
  `output_path`. It defaults to Markdown and writes only when given an output path.

All tools take `paper_path` and optional `main_tex`. Bibliography and report
tools default to `offline=true`. Pass `offline=false` to enable metadata
lookups. The bibliography tool accepts a list of `sources`, including `openalex`.
OpenAlex limits keyless requests with a small shared daily budget; set the
optional `OPENALEX_API_KEY` (free key) and `OPENALEX_MAILTO` environment variables
to use your own budget. The key is sent only to OpenAlex and is never cached.
The bibliography and report tools accept `strict_doi` (default false). The table and
report tools accept `log_paths`, and the table tool accepts `rounding_tolerance`.

### Codex

Add this section to `~/.codex/config.toml`.

```toml
[mcp_servers.preprint-lint]
command = "uvx"
args = ["--from", "/absolute/path/preprint-lint", "preprint-lint-mcp"]
```

### Claude Code

```sh
claude mcp add preprint-lint -- uvx --from /absolute/path/preprint-lint preprint-lint-mcp
```

For project configuration, put the following in `.mcp.json`.

```json
{
  "mcpServers": {
    "preprint-lint": {
      "command": "uvx",
      "args": ["--from", "/absolute/path/preprint-lint", "preprint-lint-mcp"]
    }
  }
}
```

### Cursor

Save this configuration in `.cursor/mcp.json`.

```json
{
  "mcpServers": {
    "preprint-lint": {
      "command": "uvx",
      "args": ["--from", "/absolute/path/preprint-lint", "preprint-lint-mcp"]
    }
  }
}
```

## Tests

`uv run pytest -q` runs offline. HTTP mocks cover the online bibliography
checks. Integration tests exercise all report formats, a real stdio client
and server, and the hashes of every file in the original fixture.

## Before and after

The two examples show complete Markdown stdout. Both papers use the same
experiment logs. The corrected copy fixes the numeric claims, references,
assets and bibliography separately from the audit.

### Before

`uv run preprint-lint audit tests/fixtures/sample_paper --offline`

```markdown
# preprint-lint audit — main.tex

## Summary

| Category | Errors | Warnings | Infos |
| --- | --- | --- | --- |
| Citations | 1 | 1 | 1 |
| Tables | 0 | 4 | 0 |
| References | 3 | 6 | 1 |

Table cells checked 6 (4 matched, 2 mismatched), skipped 0 (0 ambiguous).

## Citations

| Severity | Location | Kind | Message | Expected | Found | Suggestion |
| --- | --- | --- | --- | --- | --- | --- |
| error | main.tex:13 | undefined_citation | No entry for zhang2024moevla |  |  |  |
| warning | refs.bib:54 | unused_bib_entry | kingma2014adam is never cited |  |  |  |
| info | refs.bib:42 | missing_doi | No DOI for deng2009imagenet |  |  |  |

## Tables

| Severity | Location | Kind | Message | Expected | Found | Suggestion |
| --- | --- | --- | --- | --- | --- | --- |
| warning | main.tex:31 | value_mismatch | Shared Success (%) ↑ (success_rate) shows 79.0, expected 84.0 from logs/eval_stdout.log (run Shared, raw 0.84) (low confidence). | 84.0 | 79.0 |  |
| warning | main.tex:32 | rounding_drift | Ours Success (%) ↑ (success_rate) shows 87.4, expected 87.3 from logs/eval_stdout.log (run Ours, raw 0.8734) (low confidence). | 87.3 | 87.4 |  |
| warning | main.tex:30 | bold_not_best | Dense has a bold Latency (ms) ↓ value of 18.0. Ours scored best at 12.0 and the best score is not bold. |  | 18.0 |  |
| warning | main.tex:20 | prose_claim_mismatch | The success rate claim gives 6.1, expected 5.0 points. | 5.0 | 6.1 |  |

## References

| Severity | Location | Kind | Message | Expected | Found | Suggestion |
| --- | --- | --- | --- | --- | --- | --- |
| error | main.tex:21 | undefined_ref | Undefined reference to sec:failures. |  |  |  |
| error | main.tex:48 | duplicate_label | Duplicate sec:eval, first seen at main.tex:17. |  |  |  |
| error | main.tex:54 | missing_asset | Missing includegraphics target figures/rollout.png. |  |  |  |
| warning | main.tex:42 | float_not_referenced | Unreferenced table tab:config. |  |  |  |
| warning | main.tex:51 | overleaf_hostile | Absolute path /home/user/fig.png is not portable. |  |  |  |
| warning | main.tex:52 | overleaf_hostile | Replace backslashes in figures\\\\plot.png with forward slashes: figures/plot.png. |  |  |  |
| warning | main.tex:53 | overleaf_hostile | Spaces in path figures/task grid.png can cause portability problems. |  |  |  |
| warning | main.tex:55 | overleaf_hostile | \\write18 requests shell escape. |  |  |  |
| warning | sections/method.tex:2 | inconsistent_notation | o_t appears as o_t at main.tex:11 and \\mathbf{o}_t at sections/method.tex:2. |  |  |  |
| info | sections/method.tex:1 | unused_label | Unused section label sec:routing. |  |  |  |

Read-only guarantee — LaTeX and BibTeX inputs are never modified.
```

### After

`uv run preprint-lint audit tests/fixtures/sample_paper_fixed --offline`

```markdown
# preprint-lint audit — main.tex

## Summary

| Category | Errors | Warnings | Infos |
| --- | --- | --- | --- |
| Citations | 0 | 0 | 0 |
| Tables | 0 | 0 | 0 |
| References | 0 | 0 | 0 |

Table cells checked 6 (6 matched, 0 mismatched), skipped 0 (0 ambiguous).

## Citations

| Severity | Location | Kind | Message | Expected | Found | Suggestion |
| --- | --- | --- | --- | --- | --- | --- |

## Tables

| Severity | Location | Kind | Message | Expected | Found | Suggestion |
| --- | --- | --- | --- | --- | --- | --- |

## References

| Severity | Location | Kind | Message | Expected | Found | Suggestion |
| --- | --- | --- | --- | --- | --- | --- |

Read-only guarantee — LaTeX and BibTeX inputs are never modified.
```
