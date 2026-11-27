# Examples

Three small, realistic fixtures are included. They are plain text, so they can be
pasted into any CI system or generated from a saved run log.

| File | What it demonstrates |
| --- | --- |
| `fixtures/code-failure.log` | Test assertion, Python exception, npm error and a non-zero exit — mostly code-caused. |
| `fixtures/ci-infra-failure.log` | Runner loss, runner image unavailability, network timeout and disk pressure — mostly CI-caused. |
| `fixtures/flaky-slow.log` | Retry/flaky signals plus two steps slower than the default 60-second threshold. |

## Analyze every fixture

```bash
python -m runlog_lens.cli analyze examples/fixtures/*.log --format json
```

## Analyze one fixture with a strict flake budget

```bash
python -m runlog_lens.cli analyze examples/fixtures/flaky-slow.log \
  --max-flaky-checks 0 \
  --max-slow-steps 1
```

The second command exits `1` because two flaky signals and two slow steps were
found. Use `--format json` to feed the exact counts into another script.
