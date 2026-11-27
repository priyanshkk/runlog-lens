"""Unit tests for the pure analysis core."""

from __future__ import annotations

import unittest
from pathlib import Path

from runlog_lens import __version__
from runlog_lens.core import (
    CAUSE_CLEAN,
    CAUSE_CI,
    CAUSE_CODE,
    CAUSE_FLAKY,
    CAUSE_UNKNOWN,
    DEFAULT_SLOW_SECONDS,
    Gate,
    InputError,
    analyze_files,
    analyze_text,
    build_report,
    evaluate,
    format_json,
    format_markdown,
)

FIXTURES = Path(__file__).resolve().parents[1] / "examples" / "fixtures"


class VersionTests(unittest.TestCase):
    def test_package_version_is_exposed(self) -> None:
        self.assertEqual(__version__, "0.1.0")


class LineClassificationTests(unittest.TestCase):
    def test_clean_line_has_no_findings(self) -> None:
        run = analyze_text("job completed successfully")
        self.assertEqual(run.findings, ())
        self.assertEqual(run.cause, CAUSE_CLEAN)

    def test_generic_error_is_unknown_cause(self) -> None:
        run = analyze_text("Error: something broke")
        self.assertEqual(len(run.findings), 1)
        self.assertEqual(run.findings[0].cause, CAUSE_UNKNOWN)
        self.assertEqual(run.findings[0].rule, "generic-failure")

    def test_python_exception_is_code_caused(self) -> None:
        run = analyze_text("AssertionError: expected 1")
        self.assertEqual(run.findings[0].cause, CAUSE_CODE)
        self.assertEqual(run.findings[0].rule, "python-exception")

    def test_runner_loss_is_ci_caused(self) -> None:
        run = analyze_text("ERROR: lost communication with runner")
        self.assertEqual(run.findings[0].cause, CAUSE_CI)
        self.assertEqual(run.findings[0].rule, "runner-disconnect")

    def test_rate_limit_is_ci_caused(self) -> None:
        run = analyze_text("rate limit exceeded for API")
        self.assertEqual(run.findings[0].cause, CAUSE_CI)
        self.assertEqual(run.findings[0].rule, "rate-limit")

    def test_retry_is_flaky_signal(self) -> None:
        run = analyze_text("retrying job attempt 2")
        self.assertEqual(run.findings[0].cause, CAUSE_FLAKY)
        self.assertEqual(run.findings[0].severity, "warning")

    def test_generic_warning_is_not_an_error(self) -> None:
        run = analyze_text("warning: legacy config still present")
        self.assertEqual(run.findings[0].severity, "warning")
        self.assertEqual(run.findings[0].cause, CAUSE_UNKNOWN)

    def test_nonzero_exit_is_error(self) -> None:
        run = analyze_text("Process completed with exit code 1")
        self.assertEqual(run.findings[0].rule, "generic-failure")
        self.assertEqual(run.findings[0].severity, "error")

    def test_ansi_codes_are_stripped_from_evidence(self) -> None:
        run = analyze_text("\x1b[31mERROR: boom\x1b[0m")
        self.assertNotIn("\x1b", run.findings[0].evidence)
        self.assertTrue(run.findings[0].evidence.startswith("ERROR: boom"))

    def test_long_evidence_is_truncated(self) -> None:
        run = analyze_text("error " + "x" * 300)
        self.assertEqual(len(run.findings[0].evidence), 180)
        self.assertTrue(run.findings[0].evidence.endswith("…"))

    def test_line_numbers_are_one_based(self) -> None:
        run = analyze_text("all good\n\nERROR: bad")
        self.assertEqual(run.findings[0].line, 3)
        self.assertEqual(run.line_count, 3)


class SlowStepTests(unittest.TestCase):
    def test_explicit_second_duration_is_detected(self) -> None:
        run = analyze_text("Run tests (12.5s)", slow_seconds=10)
        self.assertEqual(len(run.slow_steps), 1)
        self.assertAlmostEqual(run.slow_steps[0].seconds, 12.5)
        self.assertEqual(run.slow_steps[0].name, "tests")
        self.assertEqual(run.slow_steps[0].line, 1)

    def test_minute_duration_is_converted(self) -> None:
        run = analyze_text("Run deploy took 2m3s", slow_seconds=60)
        self.assertAlmostEqual(run.slow_steps[0].seconds, 123)

    def test_subthreshold_duration_is_ignored(self) -> None:
        run = analyze_text("Run fast test (1.2s)", slow_seconds=60)
        self.assertEqual(run.slow_steps, ())

    def test_first_qualifying_duration_is_used(self) -> None:
        run = analyze_text("Run tests (12s) then cleanup (300s)", slow_seconds=60)
        self.assertAlmostEqual(run.slow_steps[0].seconds, 300)

    def test_negative_slow_threshold_is_rejected(self) -> None:
        with self.assertRaises(InputError):
            analyze_text("ok", slow_seconds=-1)


class FileAndFixtureTests(unittest.TestCase):
    def test_empty_path_list_is_rejected(self) -> None:
        with self.assertRaises(InputError):
            analyze_files([])

    def test_missing_file_raises_input_error(self) -> None:
        with self.assertRaises(InputError):
            analyze_files([str(FIXTURES / "does-not-exist.log")])

    def test_code_failure_fixture_is_code_dominant(self) -> None:
        run = analyze_files([str(FIXTURES / "code-failure.log")])[0]
        self.assertEqual(run.cause, CAUSE_CODE)
        self.assertGreater(run.counts["code_caused"], run.counts["ci_caused"])
        self.assertGreaterEqual(run.counts["errors"], 5)

    def test_ci_failure_fixture_is_ci_dominant(self) -> None:
        run = analyze_files([str(FIXTURES / "ci-infra-failure.log")])[0]
        self.assertEqual(run.cause, CAUSE_CI)
        self.assertGreaterEqual(run.counts["ci_caused"], 4)

    def test_flaky_fixture_has_two_flaky_signals_and_two_slow_steps(self) -> None:
        run = analyze_files([str(FIXTURES / "flaky-slow.log")])[0]
        self.assertEqual(run.counts["flaky_checks"], 2)
        self.assertEqual(run.counts["slow_steps"], 2)

    def test_counts_sum_to_total_findings(self) -> None:
        run = analyze_files([str(FIXTURES / "ci-infra-failure.log")])[0]
        counts = run.counts
        cause_sum = (
            counts["ci_caused"]
            + counts["code_caused"]
            + counts["flaky_checks"]
            + counts["unknown_cause"]
        )
        self.assertEqual(cause_sum, counts["findings"])


class GateTests(unittest.TestCase):
    def test_fail_on_any_rejects_errors(self) -> None:
        run = analyze_text("ERROR: broken")
        verdict = evaluate([run], Gate(fail_on="any"))
        self.assertFalse(verdict["passed"])
        self.assertTrue(verdict["reasons"])

    def test_fail_on_none_accepts_errors(self) -> None:
        run = analyze_text("ERROR: broken")
        verdict = evaluate([run], Gate(fail_on="none"))
        self.assertTrue(verdict["passed"])

    def test_fail_on_ci_ignores_code_errors(self) -> None:
        run = analyze_text("AssertionError: bad value")
        verdict = evaluate([run], Gate(fail_on="ci"))
        self.assertTrue(verdict["passed"])

    def test_fail_on_flaky_rejects_retry(self) -> None:
        run = analyze_text("retrying flaky test")
        verdict = evaluate([run], Gate(fail_on="flaky"))
        self.assertFalse(verdict["passed"])

    def test_max_slow_steps_threshold(self) -> None:
        runs = analyze_files([str(FIXTURES / "flaky-slow.log")])
        self.assertFalse(evaluate(runs, Gate(fail_on="none", max_slow_steps=1))["passed"])
        self.assertTrue(evaluate(runs, Gate(fail_on="none", max_slow_steps=2))["passed"])

    def test_max_ci_findings_threshold(self) -> None:
        runs = analyze_files([str(FIXTURES / "ci-infra-failure.log")])
        self.assertFalse(evaluate(runs, Gate(fail_on="none", max_ci_findings=0))["passed"])

    def test_invalid_fail_on_is_rejected(self) -> None:
        with self.assertRaises(InputError):
            evaluate([], Gate(fail_on="everything"))

    def test_negative_maximum_is_rejected(self) -> None:
        with self.assertRaises(InputError):
            evaluate([], Gate(max_ci_findings=-1))

    def test_default_slow_threshold_constant(self) -> None:
        self.assertEqual(DEFAULT_SLOW_SECONDS, 60.0)


class ReportTests(unittest.TestCase):
    def test_report_is_deterministic(self) -> None:
        runs = analyze_files([str(FIXTURES / "flaky-slow.log")])
        gate = Gate(fail_on="none")
        first = format_json(build_report(runs, gate))
        second = format_json(build_report(runs, gate))
        self.assertEqual(first, second)
        self.assertIn('"tool": "runlog-lens"', first)

    def test_markdown_report_contains_failed_status(self) -> None:
        runs = analyze_files([str(FIXTURES / "code-failure.log")])
        report = build_report(runs, Gate(fail_on="any"))
        self.assertIn("**Status:** FAIL", format_markdown(report))

    def test_multiple_runs_are_aggregated(self) -> None:
        paths = [str(FIXTURES / name) for name in ("code-failure.log", "ci-infra-failure.log")]
        report = build_report(analyze_files(paths), Gate(fail_on="none"))
        self.assertEqual(len(report["runs"]), 2)
        self.assertGreaterEqual(report["totals"]["findings"], 10)
        self.assertGreaterEqual(report["totals"]["ci_caused"], 4)
        self.assertGreaterEqual(report["totals"]["code_caused"], 5)


if __name__ == "__main__":
    unittest.main()
