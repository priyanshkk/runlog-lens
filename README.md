# runlog-lens

**Offline CI run-log analyzer for failure causes, flaky checks and slow steps.**

[![ci](https://img.shields.io/github/actions/workflow/status/priyanshkk/runlog-lens/ci.yml?branch=main&style=for-the-badge&logo=githubactions&logoColor=00FFC6&label=ci&labelColor=070C18&color=070C18)](https://github.com/priyanshkk/runlog-lens/actions/workflows/ci.yml)
[![python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-00FFC6?style=for-the-badge&labelColor=070C18&color=070C18)](https://www.python.org/)
[![license](https://img.shields.io/badge/license-MIT-00FFC6?style=for-the-badge&labelColor=070C18&color=070C18)](LICENSE)
[![offline](https://img.shields.io/badge/network-zero%20calls-7C9CFF?style=for-the-badge&labelColor=070C18&color=070C18)](#scope-and-limitations)

`runlog-lens` reads plain-text CI logs you already have and answers three narrow questions:

1. **What broke?** — test failures, exceptions, build errors, non-zero exits.
2. **Whose problem is it?** — CI/infrastructure evidence vs application-code evidence.
3. **What keeps the pipeline slow or unreliable?** — retry/flaky signals and steps above a duration threshold.

It is a **deterministic text analyzer**, not an agent. It does not call an LLM, does not
open a browser, does not upload logs and does not modify your repository. Same input
bytes → same report, every time.

## Why this exists

While checking [GitHub Trending](https://github.com/trending?since=daily) on
**2026-11-27**, one of the standout repositories was
[`Tracer-Cloud/opensre`](https://github.com/Tracer-Cloud/opensre), described as an
open-source agent for CI/CD reliability. That trend made one pain very visible: CI
tells you a run failed, but not *why*, and teams waste time deciding whether to blame
the runner or their own code.

`runlog-lens` is an **independent, smaller take** on that problem. It is deliberately
not a clone: no agent loop, no self-hosted model, no fix generation, no branding or
implementation copied from that project. It is a portable Python CLI for the part
that can be solved with transparent rules and zero dependencies — turning an existing
log into an auditable reliability report.

## Features

- **Cause labels** for every finding: `ci`, `code`, `flaky`, `unknown`.
- **Dominant cause** per log file, with explicit counts instead of a black-box score.
- **Flaky/retry detection** for `retry`, `attempt 2`, `re-run`, `flaky`, `intermittent` and `passed on second attempt`.
- **Slow-step detection** for `(12.5s)`, `took 2m3s`, `in 120s` and `| 94s` style durations.
- **Markdown and JSON reports**; JSON is stable and safe for CI scripts.
- **Configurable gates**: `--fail-on`, `--max-ci-findings`, `--max-flaky-checks`, `--max-slow-steps`.
- **Multi-log analysis** in one command, with aggregate totals.
- **ANSI stripping and evidence truncation** so coloured terminal logs do not pollute reports.
- **Python 3.10+ standard library only** — no install-time downloads, no API keys, no telemetry.
- **47 tests** and GitHub Actions CI on Python 3.10, 3.11 and 3.12.

## Install

Requires Python 3.10 or newer.

```bash
python -m pip install .
runlog-lens --version
```

Development / direct source use:

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
python -m runlog_lens.cli --help
```

No virtual environment is created for you; use one if you prefer.

## Quick start

The repository includes three realistic fixtures in `examples/fixtures/`.

```bash
# Human-readable report for one code failure
runlog-lens analyze examples/fixtures/code-failure.log

# JSON report for a CI script; gate disabled so the command exits 0
runlog-lens analyze examples/fixtures/ci-infra-failure.log \
  --format json --fail-on none

# All fixtures at once, with a flake budget and a slow-step budget
runlog-lens analyze examples/fixtures/*.log \
  --max-flaky-checks 0 --max-slow-steps 1

# Run without installing
python -m runlog_lens.cli analyze examples/fixtures/flaky-slow.log
```

## CLI reference

```text
runlog-lens [--version] analyze LOG [LOG ...]
            [--format markdown|json]
            [--slow-seconds FLOAT]
            [--fail-on none|any|ci|code|flaky|slow]
            [--max-ci-findings N]
            [--max-flaky-checks N]
            [--max-slow-steps N]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `LOG` | required | One or more UTF-8 plain-text log files. Invalid bytes are replaced, not crashed on. |
| `--format` | `markdown` | Report format. `json` is deterministic and machine-parseable. |
| `--slow-seconds` | `60` | Flag a step whose reported duration is **>=** this value. Must be >= 0. |
| `--fail-on` | `any` | Which signal makes the process exit `1`. `none` reports without gating. |
| `--max-ci-findings` | unset | Fail when total CI-caused findings exceed `N`. |
| `--max-flaky-checks` | unset | Fail when total flaky signals exceed `N`. |
| `--max-slow-steps` | unset | Fail when total slow steps exceed `N`. |

### Exit codes

| Code | Meaning |
| ---: | --- |
| `0` | Report generated and gate passed. |
| `1` | Report generated but a gate rule failed. The report is still written to stdout. |
| `2` | Bad usage, invalid argument or unreadable input file. |

## What gets detected

Rules are ordered by specificity. The **first matching rule** labels the line, so a
runner disconnect is not downgraded to a generic error, and a retry line is counted
as flaky even when it mentions a network timeout.

| Rule | Cause | Severity | Example signal |
| --- | --- | --- | --- |
| `runner-disconnect` | `ci` | error | `lost communication with runner`, `runner ... shutdown` |
| `runner-provision` | `ci` | error | `self-hosted runner unavailable`, `runner image ... unavailable` |
| `disk-space` | `ci` | error | `no space left`, `disk quota`, `out of disk` |
| `memory-pressure` | `ci` | error | `OOM`, `killed process`, `memory limit exceeded` |
| `retry-signal` | `flaky` | warning | `retrying`, `attempt 2`, `re-run`, `flaky`, `intermittent` |
| `infra-network` | `ci` | error | `ECONNRESET`, `DNS`, `connection timed out`, `503` |
| `rate-limit` | `ci` | error | `rate limit`, `too many requests`, `quota exceeded` |
| `credentials` | `ci` | error | `token expired`, `resource not accessible`, `unauthorized` |
| `dependency-fetch` | `ci` | error | `pip install ... failed`, `docker pull ... timeout` |
| `python-exception` | `code` | error | `Traceback`, `AssertionError`, `ValueError`, `ModuleNotFoundError` |
| `test-failure` | `code` | error | `FAIL tests/...`, `pytest ... failed`, `jest ... failed` |
| `static-check` | `code` | error | `ruff/mypy/eslint/tsc ... failed` |
| `build-failure` | `code` | error | `build failed`, `npm ERR!`, `could not compile` |
| `generic-failure` | `unknown` | error | `error`, `failed`, `exit code 1`, `timed out` |
| `generic-warning` | `unknown` | warning | `warning`, `deprecated`, `skipped` |

A normal successful line such as `Run pip install -r requirements.txt (18.7s)` is
**not** a finding: dependency-fetch requires an explicit failure word near the
command. Duration alone only becomes a slow step when it crosses `--slow-seconds`.

### Dominant cause

For each run, counts are compared in this fixed order:

```text
ci → code → flaky → unknown → clean
```

The largest count wins; ties prefer the earlier label in that list. The report always
shows all four counts, so a `ci` verdict with one code-caused line is still visible.

### Slow-step parsing

Supported duration forms:

- `Run integration suite (94.2s)`
- `Run deploy took 2m3s`
- `Run docker build --tag app . | 120s`
- `cleanup in 75 seconds`

The step name is the text before the duration, with timestamps, `[brackets]`,
`Run`/`Post`/`Job`/`Step` prefixes and trailing separators removed. When several
durations appear on one line, the first one at or above the threshold is used.

## Sample output

### Markdown

Command: `runlog-lens analyze examples/fixtures/ci-infra-failure.log --fail-on none`

```markdown
# Runlog Lens Report

**Status:** PASS

## Totals

| Metric | Value |
| --- | ---: |
| Findings | 6 |
| Error findings | 5 |
| Warning findings | 1 |
| CI-caused findings | 4 |
| Code-caused findings | 0 |
| Flaky signals | 1 |
| Unknown-cause findings | 1 |
| Slow steps | 0 |

## Gate

- `fail_on`: `none`
- `slow_seconds`: `60.0`

## Run: `examples/fixtures/ci-infra-failure.log`

- Lines: 8
- Dominant cause: `ci`
- Findings: 6 (5 error, 1 warning)
- CI / code / flaky / unknown: 4 / 0 / 1 / 1

| Line | Severity | Cause | Rule | Evidence |
| ---: | --- | --- | --- | --- |
| 3 | warning | flaky | `retry-signal` | WARNING: retrying download due to connection timed out |
| 4 | error | ci | `runner-disconnect` | ERROR: lost communication with runner |
| 5 | error | ci | `runner-disconnect` | The self-hosted runner was shutdown during the job |
| 6 | error | ci | `runner-provision` | ERROR: runner image requested by the job is unavailable |
| 7 | error | ci | `disk-space` | error: no space left on device |
| 8 | error | unknown | `generic-failure` | Process completed with exit code 1 |
```

### JSON

Command: `runlog-lens analyze examples/fixtures/flaky-slow.log --format json --fail-on none`

```json
{
  "tool": "runlog-lens",
  "version": "0.1.0",
  "passed": true,
  "reasons": [],
  "thresholds": {
    "slow_seconds": 60.0,
    "fail_on": "none",
    "max_ci_findings": null,
    "max_flaky_checks": null,
    "max_slow_steps": null
  },
  "totals": {
    "findings": 2,
    "errors": 0,
    "warnings": 2,
    "ci_caused": 0,
    "code_caused": 0,
    "flaky_checks": 2,
    "unknown_cause": 0,
    "slow_steps": 2
  },
  "runs": [
    {
      "name": "examples/fixtures/flaky-slow.log",
      "line_count": 4,
      "cause": "flaky",
      "counts": {
        "findings": 2,
        "errors": 0,
        "warnings": 2,
        "ci_caused": 0,
        "code_caused": 0,
        "flaky_checks": 2,
        "unknown_cause": 0,
        "slow_steps": 2
      },
      "findings": [
        {
          "severity": "warning",
          "cause": "flaky",
          "rule": "retry-signal",
          "line": 2,
          "evidence": "[retry] test_payment_retry passed on second attempt"
        },
        {
          "severity": "warning",
          "cause": "flaky",
          "rule": "retry-signal",
          "line": 3,
          "evidence": "WARNING: flaky test detected in checkout.spec.ts"
        }
      ],
      "slow_steps": [
        { "name": "integration suite", "seconds": 94.2, "line": 1 },
        { "name": "docker build --tag app .", "seconds": 120.0, "line": 4 }
      ]
    }
  ]
}
```

## Use it in GitHub Actions

```yaml
- name: Run tests and keep the log
  run: python -m unittest discover -s tests -v 2>&1 | tee test-run.log

- name: Install runlog-lens
  run: python -m pip install .

- name: Analyze reliability signals
  run: |
    runlog-lens analyze test-run.log \
      --format json --fail-on none > runlog-report.json
    cat runlog-report.json
```

To make flakes a hard gate, replace `--fail-on none` with
`--max-flaky-checks 0`; add `--max-slow-steps 3` if you also want a duration budget.

## Project layout

```text
runlog-lens/
├── runlog_lens/
│   ├── __init__.py      # version export
│   ├── core.py          # rules, parsing, reports, gates
│   └── cli.py           # argparse CLI and exit codes
├── examples/
│   ├── README.md
│   └── fixtures/*.log   # code, CI and flaky/slow samples
├── tests/
│   ├── test_core.py
│   └── test_cli.py
├── .github/workflows/ci.yml
├── pyproject.toml
├── CHANGELOG.md
├── CONTRIBUTING.md
├── SECURITY.md
└── LICENSE
```

## Testing

```bash
python -m unittest discover -s tests -v
```

Current suite: **47 tests** covering classification, duration parsing, evidence
handling, file errors, gates, report determinism and CLI exit codes. CI runs the
same suite on Python 3.10, 3.11 and 3.12.

## Scope and limitations

- It reads **plain text**. Structured GitHub Actions API JSON is not an input format.
- It uses **transparent regex rules**, so unusual log wording can be labelled `unknown`; that is intentional rather than guessed.
- It does **not** fetch logs, call APIs, infer from history across runs or propose fixes.
- It does **not** claim to know root cause with certainty. `ci` and `code` are evidence labels to speed up human triage.
- Durations must be explicitly present in the text; wall-clock timing is not inferred from timestamps.

## Contributing

Bug reports, rule improvements and new fixtures are welcome. See
[CONTRIBUTING.md](CONTRIBUTING.md) for the local workflow and test expectations.

## Security

No secrets, tokens or network access are handled. Report issues privately as
described in [SECURITY.md](SECURITY.md).

## License

MIT — see [LICENSE](LICENSE).

Built by [priyanshkk](https://github.com/priyanshkk) ·
[portfolio](https://priyanshkk.github.io/)
