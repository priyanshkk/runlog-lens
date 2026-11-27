"""Command-line interface for runlog-lens."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from . import __version__
from .core import (
    DEFAULT_SLOW_SECONDS,
    Gate,
    InputError,
    analyze_files,
    build_report,
    format_json,
    format_markdown,
)


def _non_negative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"must be an integer, got {value!r}") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return number


def _non_negative_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"must be a number, got {value!r}") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return number


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI parser."""
    parser = argparse.ArgumentParser(
        prog="runlog-lens",
        description=(
            "Analyze CI run logs offline for failure causes, flaky checks "
            "and slow steps."
        ),
        epilog="Exit codes: 0 = gate passed, 1 = gate failed, "
        "2 = bad input or usage.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"runlog-lens {__version__}",
        help="show the version and exit",
    )
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    analyze = subparsers.add_parser(
        "analyze",
        description="Analyze one or more UTF-8 CI log files.",
        help="analyze CI log files",
    )
    analyze.add_argument(
        "logs",
        metavar="LOG",
        nargs="+",
        help="one or more plain-text CI log files",
    )
    analyze.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="report format (default: markdown)",
    )
    analyze.add_argument(
        "--slow-seconds",
        type=_non_negative_float,
        default=DEFAULT_SLOW_SECONDS,
        metavar="FLOAT",
        help="flag steps at or above this duration (default: 60)",
    )
    analyze.add_argument(
        "--fail-on",
        choices=("none", "any", "ci", "code", "flaky", "slow"),
        default="any",
        help="which signal fails the gate (default: any)",
    )
    analyze.add_argument(
        "--max-ci-findings",
        type=_non_negative_int,
        metavar="N",
        help="fail when CI-caused findings exceed N",
    )
    analyze.add_argument(
        "--max-flaky-checks",
        type=_non_negative_int,
        metavar="N",
        help="fail when flaky signals exceed N",
    )
    analyze.add_argument(
        "--max-slow-steps",
        type=_non_negative_int,
        metavar="N",
        help="fail when slow steps exceed N",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the process exit code."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)

    try:
        runs = analyze_files(args.logs, slow_seconds=args.slow_seconds)
        gate = Gate(
            fail_on=args.fail_on,
            max_ci_findings=args.max_ci_findings,
            max_flaky_checks=args.max_flaky_checks,
            max_slow_steps=args.max_slow_steps,
        )
        report = build_report(runs, gate, slow_seconds=args.slow_seconds)
    except InputError as exc:
        print(f"runlog-lens: error: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        sys.stdout.write(format_json(report))
    else:
        sys.stdout.write(format_markdown(report))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
