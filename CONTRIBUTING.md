# Contributing to runlog-lens

Thanks for helping improve offline CI reliability tooling.

## Local setup

```bash
git clone https://github.com/priyanshkk/runlog-lens.git
cd runlog-lens
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
```

## What belongs in this project

- Deterministic, standard-library-only Python 3.10+ code.
- Rules that a human can read and audit in `runlog_lens/core.py`.
- Small plain-text fixtures that reproduce a real classification problem.
- Tests for both the pure core and the CLI exit codes.

## Adding a rule

1. Add a named `_rule(...)` entry in the correct position in `RULES`.
2. Keep cause labels to `ci`, `code`, `flaky` or `unknown`.
3. Add a focused test in `tests/test_core.py`.
4. Add or update a fixture if the signal is easier to understand with real text.
5. Update the rule table in `README.md`.

Remember: first matching rule wins, so order is part of the behaviour.

## Pull request checklist

- `python -m unittest discover -s tests -v` passes.
- `runlog-lens analyze examples/fixtures/*.log --format json --fail-on none` returns exit `0`.
- Report output contains no timestamps, hostnames or absolute local paths beyond the supplied log path.
- Docs match the implemented flags and defaults.

## Style

Keep functions small, prefer explicit keyword arguments, and avoid dependencies.
No telemetry, no network and no generated files in commits.
