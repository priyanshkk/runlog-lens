# Changelog

All notable changes are documented here. Format follows Keep a Changelog-style
headings; the project uses semantic versioning.

## [0.1.0] - 2026-11-27

### Added

- Offline log analysis with 15 named rules and `ci` / `code` / `flaky` / `unknown` cause labels.
- Per-run dominant cause and aggregate totals across multiple log files.
- Slow-step detection for second and minute duration formats with configurable threshold.
- Markdown and deterministic JSON reports.
- Gates: `--fail-on`, `--max-ci-findings`, `--max-flaky-checks`, `--max-slow-steps`.
- Three plain-text example fixtures and an examples guide.
- 47 unit and CLI tests.
- GitHub Actions CI on Python 3.10, 3.11 and 3.12.
- MIT license, contributing guide, security policy and project metadata.
