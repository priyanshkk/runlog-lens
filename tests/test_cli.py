"""CLI-level tests using main() directly, with no subprocesses or network."""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from runlog_lens.cli import main

FIXTURES = Path(__file__).resolve().parents[1] / "examples" / "fixtures"


def run_cli(*args: str) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(list(args))
    return code, stdout.getvalue(), stderr.getvalue()


class CliTests(unittest.TestCase):
    def test_version_flag(self) -> None:
        code, out, err = run_cli("--version")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("runlog-lens 0.1.0", out)

    def test_missing_command_is_usage_error(self) -> None:
        code, _, err = run_cli()
        self.assertEqual(code, 2)
        self.assertIn("usage:", err)

    def test_default_markdown_report_fails_on_error_fixture(self) -> None:
        code, out, _ = run_cli("analyze", str(FIXTURES / "code-failure.log"))
        self.assertEqual(code, 1)
        self.assertIn("# Runlog Lens Report", out)
        self.assertIn("**Status:** FAIL", out)

    def test_json_report_with_no_gate_passes(self) -> None:
        code, out, err = run_cli(
            "analyze", str(FIXTURES / "code-failure.log"),
            "--format", "json", "--fail-on", "none",
        )
        self.assertEqual((code, err), (0, ""))
        payload = json.loads(out)
        self.assertEqual(payload["tool"], "runlog-lens")
        self.assertTrue(payload["passed"])

    def test_fail_on_ci_ignores_code_failure(self) -> None:
        code, _, _ = run_cli(
            "analyze", str(FIXTURES / "code-failure.log"), "--fail-on", "ci"
        )
        self.assertEqual(code, 0)

    def test_fail_on_ci_rejects_infra_failure(self) -> None:
        code, _, _ = run_cli(
            "analyze", str(FIXTURES / "ci-infra-failure.log"), "--fail-on", "ci"
        )
        self.assertEqual(code, 1)

    def test_slow_threshold_can_suppress_slow_steps(self) -> None:
        code, out, _ = run_cli(
            "analyze", str(FIXTURES / "flaky-slow.log"),
            "--format", "json", "--slow-seconds", "200",
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["totals"]["slow_steps"], 0)

    def test_max_ci_findings_gate(self) -> None:
        code, _, _ = run_cli(
            "analyze", str(FIXTURES / "ci-infra-failure.log"),
            "--fail-on", "none", "--max-ci-findings", "0",
        )
        self.assertEqual(code, 1)

    def test_multiple_logs_are_supported(self) -> None:
        code, out, _ = run_cli(
            "analyze",
            str(FIXTURES / "code-failure.log"),
            str(FIXTURES / "ci-infra-failure.log"),
            "--format", "json", "--fail-on", "none",
        )
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)["runs"]), 2)

    def test_missing_file_returns_exit_code_two(self) -> None:
        code, _, err = run_cli("analyze", str(FIXTURES / "missing.log"))
        self.assertEqual(code, 2)
        self.assertIn("runlog-lens: error:", err)

    def test_invalid_format_is_usage_error(self) -> None:
        code, _, err = run_cli(
            "analyze", str(FIXTURES / "code-failure.log"), "--format", "yaml"
        )
        self.assertEqual(code, 2)
        self.assertIn("invalid choice", err)

    def test_negative_threshold_is_usage_error(self) -> None:
        code, _, err = run_cli(
            "analyze", str(FIXTURES / "code-failure.log"), "--max-slow-steps", "-1"
        )
        self.assertEqual(code, 2)
        self.assertIn("must be >= 0", err)


if __name__ == "__main__":
    unittest.main()
