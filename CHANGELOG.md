# Changelog

## 0.1.1

- Added OpenAlex to the default citation sources and expanded arXiv identifier detection. Failed or unavailable lookups now report why verification was inconclusive.
- Reduced missing DOI warnings for preprints, conference papers and software. Added strict DOI checking to the CLI and MCP.
- Improved grouped LaTeX table parsing, Markdown and nested JSON matching, unit handling and bold-best checks. JSON and Markdown summaries now include numeric cell coverage.
- Made asset case checks consistent across filesystems and improved Windows support in the offline test suite.
