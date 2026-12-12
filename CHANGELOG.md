# Changelog

## 0.1.1

- Added `--version` / `-V` to the CLI and package metadata for PyPI distribution.

- Added OpenAlex to the default citation sources and expanded arXiv identifier detection. Failed or unavailable lookups now report why verification was inconclusive: an entry is only `unmatched_entry` (error) when every queried source answered; if any source failed (HTTP 202 bot check, 429, timeout, circuit open) it is reported as `lookup_failed`. OpenAlex reads optional `OPENALEX_API_KEY` and `OPENALEX_MAILTO` environment variables (the key is never written to the cache).
- Reduced missing DOI warnings for preprints, conference papers and software. Added strict DOI checking to the CLI and MCP.
- Improved grouped LaTeX table parsing, Markdown and nested JSON matching, unit handling and bold-best checks. JSON and Markdown summaries now include numeric cell coverage.
- Made asset case checks consistent across filesystems and improved Windows support in the offline test suite.
