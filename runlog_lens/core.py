"""Pure, offline analysis of CI run logs.

No network calls, no subprocesses, no timestamps in reports and no hidden state:
the same bytes in produce the same report out. The rules are intentionally
transparent so a human can audit why a line was labelled CI-caused or
code-caused.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

__version__ = "0.1.0"

DEFAULT_SLOW_SECONDS = 60.0
MAX_EVIDENCE_CHARS = 180

CAUSE_CI = "ci"
CAUSE_CODE = "code"
CAUSE_FLAKY = "flaky"
CAUSE_UNKNOWN = "unknown"
CAUSE_CLEAN = "clean"

SEVERITY_ERROR = "error"
SEVERITY_WARNING = "warning"


class InputError(Exception):
    """Raised when an input file cannot be read or an argument is invalid."""


@dataclass(frozen=True)
class Rule:
    """One named, ordered text signal."""

    name: str
    cause: str
    severity: str
    pattern: re.Pattern[str]


def _rule(
    name: str,
    cause: str,
    severity: str,
    expression: str,
) -> Rule:
    return Rule(name, cause, severity, re.compile(expression, re.IGNORECASE))


# Ordered by specificity: infrastructure evidence wins over generic failures,
# specific code exceptions win over generic "error" wording.
RULES: tuple[Rule, ...] = (
    _rule("runner-disconnect", CAUSE_CI, SEVERITY_ERROR,
          r"lost communication with (?:the )?runner|runner .{0,40}(?:disconnect|shutdown|stopped)|hosted runner .{0,40}(?:failed|lost)"),
    _rule("runner-provision", CAUSE_CI, SEVERITY_ERROR,
          r"runner provision|self-hosted runner|machine type|vm .{0,30}(?:unavailable|failed)|no runner is|runner image"),
    _rule("disk-space", CAUSE_CI, SEVERITY_ERROR,
          r"no space left|disk (?:space|quota)|out of disk|storage limit"),
    _rule("memory-pressure", CAUSE_CI, SEVERITY_ERROR,
          r"\boom\b|out of memory|killed process|memory limit exceeded"),
    _rule("retry-signal", CAUSE_FLAKY, SEVERITY_WARNING,
          r"\bflak(?:y|e)\b|\bretry(?:ing)?\b|\bretried\b|attempt\s*[2-9]\b|passed on (?:the )?(?:second|retry)|re-?run|\bintermittent\b"),
    _rule("infra-network", CAUSE_CI, SEVERITY_ERROR,
          r"econnreset|etimedout|enotfound|dns|connection timed out|network (?:timeout|failure|unreachable)|bad gateway|service unavailable|\b(?:429|502|503)\b"),
    _rule("rate-limit", CAUSE_CI, SEVERITY_ERROR,
          r"rate limit|too many requests|quota exceeded"),
    _rule("credentials", CAUSE_CI, SEVERITY_ERROR,
          r"token expired|invalid credentials|resource not accessible|permission denied|unauthorized|authentication failed"),
    _rule("dependency-fetch", CAUSE_CI, SEVERITY_ERROR,
          r"(?:error|failed|failure|timeout|timed out|denied|unavailable).{0,80}(?:docker pull|registry|npm ci|pip install|poetry install|composer install|download(?:ing)? (?:dependency|package|artifact)|cache (?:miss|restore))|(?:docker pull|registry|npm ci|pip install|poetry install|composer install|download(?:ing)? (?:dependency|package|artifact)|cache (?:miss|restore)).{0,80}(?:error|failed|failure|timeout|timed out|denied|unavailable)"),
    _rule("python-exception", CAUSE_CODE, SEVERITY_ERROR,
          r"traceback|assertionerror|syntaxerror|importerror|modulenotfounderror|typeerror|valueerror|keyerror|indexerror|runtimeerror"),
    _rule("test-failure", CAUSE_CODE, SEVERITY_ERROR,
          r"\bfailed\b.{0,60}(?:test|suite|spec)|(?:test|suite|spec).{0,60}\bfailed\b|\bfail\s+(?:tests?|src|app)|\b(?:pytest|jest|vitest|unittest)\b.{0,80}\bfailed\b"),
    _rule("static-check", CAUSE_CODE, SEVERITY_ERROR,
          r"\b(?:ruff|eslint|mypy|tsc|pyright|black|flake8|pylint)\b.{0,80}(?:error|failed)|\blint(?:ing)? failed\b|typecheck.{0,30}failed"),
    _rule("build-failure", CAUSE_CODE, SEVERITY_ERROR,
          r"build failed|compilation failed|compile error|npm err!|go: .{0,60}(?:error|failed)|docker build.{0,60}failed|error: could not compile"),
    _rule("generic-failure", CAUSE_UNKNOWN, SEVERITY_ERROR,
          r"\berror\b|\bfail(?:ed|ure)?\b|\bexception\b|\bpanic\b|exit code [1-9]|non-zero exit|\btimed? out\b"),
    _rule("generic-warning", CAUSE_UNKNOWN, SEVERITY_WARNING,
          r"\bwarn(?:ing)?\b|\bdeprecated\b|\bskipped\b"),
)

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?\s*")
_BRACKET_RE = re.compile(r"^\[[^\]]{1,40}\]\s*")
_LEADING_COMMAND_RE = re.compile(r"^(?:Run|Post|Job|Step)\s+", re.IGNORECASE)
_MINUTE_DURATION_RE = re.compile(r"(?<![\w.])(?P<minutes>\d{1,3})m(?P<seconds>\d{1,2}(?:\.\d+)?)?s?(?![\w.])", re.IGNORECASE)
_SECOND_DURATION_RE = re.compile(r"(?<![\w.])(?P<value>\d{1,5}(?:\.\d+)?)\s*(?:s|sec|secs|seconds)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Finding:
    """A single classified log line."""

    severity: str
    cause: str
    rule: str
    line: int
    evidence: str

    def to_dict(self) -> dict[str, object]:
        return {
            "severity": self.severity,
            "cause": self.cause,
            "rule": self.rule,
            "line": self.line,
            "evidence": self.evidence,
        }


@dataclass(frozen=True)
class SlowStep:
    """A step with an explicitly reported duration."""

    name: str
    seconds: float
    line: int

    def to_dict(self) -> dict[str, object]:
        return {"name": self.name, "seconds": round(self.seconds, 3), "line": self.line}


@dataclass(frozen=True)
class RunAnalysis:
    """Analysis of one log file."""

    name: str
    line_count: int
    findings: tuple[Finding, ...]
    slow_steps: tuple[SlowStep, ...]

    @property
    def counts(self) -> dict[str, int]:
        counts = {
            "findings": len(self.findings),
            "errors": sum(1 for f in self.findings if f.severity == SEVERITY_ERROR),
            "warnings": sum(1 for f in self.findings if f.severity == SEVERITY_WARNING),
            "ci_caused": sum(1 for f in self.findings if f.cause == CAUSE_CI),
            "code_caused": sum(1 for f in self.findings if f.cause == CAUSE_CODE),
            "flaky_checks": sum(1 for f in self.findings if f.cause == CAUSE_FLAKY),
            "unknown_cause": sum(1 for f in self.findings if f.cause == CAUSE_UNKNOWN),
            "slow_steps": len(self.slow_steps),
        }
        return counts

    @property
    def cause(self) -> str:
        counts = self.counts
        if not self.findings:
            return CAUSE_CLEAN
        candidates = (
            (counts["ci_caused"], CAUSE_CI),
            (counts["code_caused"], CAUSE_CODE),
            (counts["flaky_checks"], CAUSE_FLAKY),
            (counts["unknown_cause"], CAUSE_UNKNOWN),
        )
        return max(candidates, key=lambda item: item[0])[1]

    def to_dict(self) -> dict[str, object]:
        counts = self.counts
        return {
            "name": self.name,
            "line_count": self.line_count,
            "cause": self.cause,
            "counts": counts,
            "findings": [finding.to_dict() for finding in self.findings],
            "slow_steps": [step.to_dict() for step in self.slow_steps],
        }


def _clean_line(raw: str) -> str:
    return _ANSI_RE.sub("", raw).strip()


def _evidence(text: str) -> str:
    if len(text) <= MAX_EVIDENCE_CHARS:
        return text
    return text[: MAX_EVIDENCE_CHARS - 1] + "…"


def _classify_line(text: str) -> Rule | None:
    for rule in RULES:
        if rule.pattern.search(text):
            return rule
    return None


def _durations(text: str) -> list[float]:
    found: list[float] = []
    for match in _MINUTE_DURATION_RE.finditer(text):
        minutes = int(match.group("minutes"))
        seconds = float(match.group("seconds") or 0)
        found.append(minutes * 60 + seconds)
    for match in _SECOND_DURATION_RE.finditer(text):
        found.append(float(match.group("value")))
    return found


def _step_name(text: str, match_end: int) -> str:
    before = text[:match_end]
    for pattern in (_TIMESTAMP_RE, _BRACKET_RE):
        before = pattern.sub("", before)
    before = _LEADING_COMMAND_RE.sub("", before)
    before = re.split(r"(?: took| in| completed in| finished in|\|)\s*$", before, maxsplit=1)[0]
    before = re.sub(r"\s+", " ", before).strip(" |-–—(")
    return _evidence(before[:100]) or "unnamed step"


def _slow_step(text: str, line_number: int, slow_seconds: float) -> SlowStep | None:
    for match in _MINUTE_DURATION_RE.finditer(text):
        minutes = int(match.group("minutes"))
        seconds = float(match.group("seconds") or 0)
        value = minutes * 60 + seconds
        if value >= slow_seconds:
            return SlowStep(_step_name(text, match.start()), value, line_number)
    for match in _SECOND_DURATION_RE.finditer(text):
        value = float(match.group("value"))
        if value >= slow_seconds:
            return SlowStep(_step_name(text, match.start()), value, line_number)
    return None


def analyze_text(
    text: str,
    *,
    name: str = "stdin",
    slow_seconds: float = DEFAULT_SLOW_SECONDS,
) -> RunAnalysis:
    """Analyze one UTF-8 log string without doing any I/O."""
    if slow_seconds < 0:
        raise InputError("slow_seconds must be >= 0")

    findings: list[Finding] = []
    slow_steps: list[SlowStep] = []
    line_count = 0

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line_count = line_number
        clean = _clean_line(raw_line)
        if not clean:
            continue

        rule = _classify_line(clean)
        if rule is not None:
            findings.append(
                Finding(rule.severity, rule.cause, rule.name, line_number, _evidence(clean))
            )

        slow = _slow_step(clean, line_number, slow_seconds)
        if slow is not None:
            slow_steps.append(slow)

    return RunAnalysis(name, line_count, tuple(findings), tuple(slow_steps))


def analyze_files(
    paths: list[str],
    *,
    slow_seconds: float = DEFAULT_SLOW_SECONDS,
) -> list[RunAnalysis]:
    """Analyze log files in the given order."""
    if not paths:
        raise InputError("at least one log path is required")

    runs: list[RunAnalysis] = []
    for raw_path in paths:
        path = Path(raw_path)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise InputError(f"cannot read {raw_path!r}: {exc}") from exc
        runs.append(analyze_text(text, name=raw_path, slow_seconds=slow_seconds))
    return runs


@dataclass(frozen=True)
class Gate:
    """User-configurable pass/fail policy."""

    fail_on: str = "any"
    max_ci_findings: int | None = None
    max_flaky_checks: int | None = None
    max_slow_steps: int | None = None


_VALID_FAIL_ON = frozenset({"none", "any", "ci", "code", "flaky", "slow"})


def validate_gate(gate: Gate) -> None:
    """Validate a Gate before evaluation."""
    if gate.fail_on not in _VALID_FAIL_ON:
        raise InputError(f"invalid fail-on value: {gate.fail_on!r}")
    for label, value in (
        ("max_ci_findings", gate.max_ci_findings),
        ("max_flaky_checks", gate.max_flaky_checks),
        ("max_slow_steps", gate.max_slow_steps),
    ):
        if value is not None and value < 0:
            raise InputError(f"{label} must be >= 0")


def evaluate(runs: list[RunAnalysis], gate: Gate) -> dict[str, object]:
    """Return reasons why the report failed, or an empty list when it passed."""
    validate_gate(gate)
    reasons: list[str] = []

    findings = [finding for run in runs for finding in run.findings]
    error_count = sum(1 for finding in findings if finding.severity == SEVERITY_ERROR)
    ci_count = sum(1 for finding in findings if finding.cause == CAUSE_CI)
    code_count = sum(1 for finding in findings if finding.cause == CAUSE_CODE)
    flaky_count = sum(1 for finding in findings if finding.cause == CAUSE_FLAKY)
    slow_count = sum(len(run.slow_steps) for run in runs)

    if gate.fail_on == "any" and error_count:
        reasons.append(f"{error_count} error finding(s) with --fail-on any")
    elif gate.fail_on == "ci" and ci_count:
        reasons.append(f"{ci_count} CI-caused finding(s) with --fail-on ci")
    elif gate.fail_on == "code" and code_count:
        reasons.append(f"{code_count} code-caused finding(s) with --fail-on code")
    elif gate.fail_on == "flaky" and flaky_count:
        reasons.append(f"{flaky_count} flaky signal(s) with --fail-on flaky")
    elif gate.fail_on == "slow" and slow_count:
        reasons.append(f"{slow_count} slow step(s) with --fail-on slow")

    if gate.max_ci_findings is not None and ci_count > gate.max_ci_findings:
        reasons.append(
            f"CI-caused findings {ci_count} exceed max {gate.max_ci_findings}"
        )
    if gate.max_flaky_checks is not None and flaky_count > gate.max_flaky_checks:
        reasons.append(
            f"flaky signals {flaky_count} exceed max {gate.max_flaky_checks}"
        )
    if gate.max_slow_steps is not None and slow_count > gate.max_slow_steps:
        reasons.append(f"slow steps {slow_count} exceed max {gate.max_slow_steps}")

    return {"passed": not reasons, "reasons": reasons}


def build_report(
    runs: list[RunAnalysis],
    gate: Gate,
    *,
    slow_seconds: float = DEFAULT_SLOW_SECONDS,
) -> dict[str, object]:
    """Build the JSON-serializable report object."""
    verdict = evaluate(runs, gate)
    totals: dict[str, int] = {}
    for run in runs:
        for key, value in run.counts.items():
            totals[key] = totals.get(key, 0) + value

    return {
        "tool": "runlog-lens",
        "version": __version__,
        "passed": bool(verdict["passed"]),
        "reasons": verdict["reasons"],
        "thresholds": {
            "slow_seconds": round(slow_seconds, 3),
            "fail_on": gate.fail_on,
            "max_ci_findings": gate.max_ci_findings,
            "max_flaky_checks": gate.max_flaky_checks,
            "max_slow_steps": gate.max_slow_steps,
        },
        "totals": totals,
        "runs": [run.to_dict() for run in runs],
    }


def format_json(report: dict[str, object]) -> str:
    """Serialize a report deterministically."""
    return json.dumps(report, indent=2, ensure_ascii=False) + "\n"


def format_markdown(report: dict[str, object]) -> str:
    """Render a report as compact, CI-friendly Markdown."""
    status = "PASS" if report["passed"] else "FAIL"
    thresholds = report["thresholds"]
    totals = report["totals"]
    lines = [
        "# Runlog Lens Report",
        "",
        f"**Status:** {status}",
        "",
        "## Totals",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
    ]
    label_map = {
        "findings": "Findings",
        "errors": "Error findings",
        "warnings": "Warning findings",
        "ci_caused": "CI-caused findings",
        "code_caused": "Code-caused findings",
        "flaky_checks": "Flaky signals",
        "unknown_cause": "Unknown-cause findings",
        "slow_steps": "Slow steps",
    }
    for key, label in label_map.items():
        lines.append(f"| {label} | {totals.get(key, 0)} |")

    lines.extend([
        "",
        "## Gate",
        "",
        f"- `fail_on`: `{thresholds['fail_on']}`",
        f"- `slow_seconds`: `{thresholds['slow_seconds']}`",
        f"- `max_ci_findings`: `{thresholds['max_ci_findings']}`",
        f"- `max_flaky_checks`: `{thresholds['max_flaky_checks']}`",
        f"- `max_slow_steps`: `{thresholds['max_slow_steps']}`",
    ])
    if report["reasons"]:
        lines.extend(["", "Reasons:"])
        for reason in report["reasons"]:
            lines.append(f"- {reason}")

    for run in report["runs"]:
        counts = run["counts"]
        lines.extend([
            "",
            f"## Run: `{run['name']}`",
            "",
            f"- Lines: {run['line_count']}",
            f"- Dominant cause: `{run['cause']}`",
            f"- Findings: {counts['findings']} ({counts['errors']} error, {counts['warnings']} warning)",
            f"- CI / code / flaky / unknown: {counts['ci_caused']} / {counts['code_caused']} / {counts['flaky_checks']} / {counts['unknown_cause']}",
        ])
        if run["findings"]:
            lines.extend([
                "",
                "| Line | Severity | Cause | Rule | Evidence |",
                "| ---: | --- | --- | --- | --- |",
            ])
            for finding in run["findings"]:
                evidence = str(finding["evidence"]).replace("|", "\\|")
                lines.append(
                    f"| {finding['line']} | {finding['severity']} | {finding['cause']} | "
                    f"`{finding['rule']}` | {evidence} |"
                )
        if run["slow_steps"]:
            lines.extend([
                "",
                "| Line | Seconds | Step |",
                "| ---: | ---: | --- |",
            ])
            for step in run["slow_steps"]:
                name = str(step["name"]).replace("|", "\\|")
                lines.append(f"| {step['line']} | {step['seconds']} | {name} |")

    lines.extend(["", f"_Generated offline by runlog-lens {report['version']}._", ""])
    return "\n".join(lines)
