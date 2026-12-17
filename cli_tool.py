#!/usr/bin/env python3
"""SoftFail CI — GitHub Actions allow-failure policy linter, classifier, and generator.

Stage-1 open-source utility by IronPebble Labs (MIT License).
Zero third-party runtime dependencies (uses Python 3.10+ stdlib; PyYAML optional).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class LintFinding:
    code: str
    severity: str  # "error" | "warning" | "info"
    file: str
    line: int
    job: str
    message: str
    fix: str


@dataclass
class WorkflowJob:
    job_id: str
    line: int
    continue_on_error: str | None = None
    allow_failure_raw: str | None = None
    has_matrix: bool = False
    fail_fast: str | None = None
    needs: list[str] = field(default_factory=list)


@dataclass
class ParsedWorkflow:
    path: str
    name: str
    jobs: dict[str, WorkflowJob]
    permissions_checks: str | None = None


@dataclass
class PolicyRule:
    job: str
    reason: str = ""
    owner: str = ""
    expires: str = ""
    branches: list[str] = field(default_factory=list)
    matrix_match: str = ""


def _strip_yaml_comment(line: str) -> str:
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx]
    return line


def _clean_scalar(val: str) -> str:
    val = val.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        return val[1:-1]
    return val


def parse_workflow_yaml(text: str, path: str = "<stdin>") -> ParsedWorkflow:
    """Lightweight indentation-aware parser for GitHub Actions workflow YAML (zero deps)."""
    lines = text.splitlines()
    wf_name = Path(path).stem if path != "<stdin>" else "workflow"
    jobs: dict[str, WorkflowJob] = {}
    permissions_checks: str | None = None

    in_jobs = False
    jobs_indent = -1
    current_job: WorkflowJob | None = None
    job_indent = -1
    in_permissions = False
    perm_indent = -1
    in_strategy = False
    strategy_indent = -1
    in_steps = False
    steps_indent = -1

    for lineno, raw in enumerate(lines, start=1):
        cleaned = _strip_yaml_comment(raw).rstrip()
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        stripped = cleaned.strip()

        if indent == 0:
            in_jobs = False
            in_permissions = False
            current_job = None
            in_strategy = False
            in_steps = False
            if stripped.startswith("name:"):
                wf_name = _clean_scalar(stripped.split(":", 1)[1]) or wf_name
            elif stripped == "jobs:":
                in_jobs = True
                jobs_indent = 0
            elif stripped.startswith("permissions:"):
                rest = stripped.split(":", 1)[1].strip()
                if rest == "write-all":
                    permissions_checks = "write"
                else:
                    in_permissions = True
                    perm_indent = 0
            continue

        if in_permissions:
            if indent <= perm_indent:
                in_permissions = False
            elif stripped.startswith("checks:"):
                permissions_checks = _clean_scalar(stripped.split(":", 1)[1])
            continue

        if not in_jobs:
            continue

        # Detect new job key directly inside jobs:
        if current_job is None or indent <= job_indent:
            if indent > jobs_indent and ":" in stripped and not stripped.startswith("-"):
                key, _, rest = stripped.partition(":")
                key = key.strip()
                if rest.strip() == "":
                    job_indent = indent
                    current_job = WorkflowJob(job_id=key, line=lineno)
                    jobs[key] = current_job
                    in_strategy = False
                    in_steps = False
                    continue

        if current_job is None:
            continue

        # Track job-level properties vs nested steps/strategy
        if in_steps and indent <= steps_indent:
            in_steps = False
        if in_strategy and indent <= strategy_indent:
            in_strategy = False

        if in_steps:
            continue

        if in_strategy:
            if stripped.startswith("matrix:"):
                current_job.has_matrix = True
            elif stripped.startswith("fail-fast:"):
                current_job.fail_fast = _clean_scalar(stripped.split(":", 1)[1]).lower()
            continue

        # Job-level keys
        if stripped.startswith("steps:"):
            in_steps = True
            steps_indent = indent
        elif stripped.startswith("strategy:"):
            in_strategy = True
            strategy_indent = indent
        elif stripped.startswith("continue-on-error:"):
            current_job.continue_on_error = _clean_scalar(stripped.split(":", 1)[1])
        elif stripped.startswith("allow-failure:") or stripped.startswith("allow_failure:"):
            current_job.allow_failure_raw = _clean_scalar(stripped.split(":", 1)[1])
        elif stripped.startswith("checks:") and indent > job_indent:
            # Job-scoped permissions
            val = _clean_scalar(stripped.split(":", 1)[1])
            if val == "write":
                permissions_checks = "write"
        elif stripped.startswith("needs:"):
            rest = stripped.split(":", 1)[1].strip()
            if rest.startswith("[") and rest.endswith("]"):
                items = [_clean_scalar(x) for x in rest[1:-1].split(",") if x.strip()]
                current_job.needs.extend(items)
            elif rest:
                current_job.needs.append(_clean_scalar(rest))

    return ParsedWorkflow(
        path=path,
        name=wf_name,
        jobs=jobs,
        permissions_checks=permissions_checks,
    )


def parse_policy_yaml(text: str) -> list[PolicyRule]:
    """Parse allow-failure.yml policy file (stdlib-only YAML subset)."""
    rules: list[PolicyRule] = []
    current: PolicyRule | None = None
    in_allow_list = False

    for raw in text.splitlines():
        cleaned = _strip_yaml_comment(raw).rstrip()
        if not cleaned.strip():
            continue
        stripped = cleaned.strip()
        if stripped in ("allow_failure:", "allow-failure:", "jobs:"):
            in_allow_list = True
            continue
        if not in_allow_list and not stripped.startswith("- "):
            continue

        if stripped.startswith("- "):
            in_allow_list = True
            if current is not None:
                rules.append(current)
            body = stripped[2:].strip()
            if body.startswith("job:"):
                current = PolicyRule(job=_clean_scalar(body.split(":", 1)[1]))
            else:
                current = PolicyRule(job=_clean_scalar(body))
            continue

        if current is not None and ":" in stripped:
            k, _, v = stripped.partition(":")
            k = k.strip().replace("-", "_")
            v = _clean_scalar(v)
            if k == "job":
                current.job = v
            elif k == "reason":
                current.reason = v
            elif k == "owner":
                current.owner = v
            elif k == "expires":
                current.expires = v
            elif k == "matrix_match":
                current.matrix_match = v
            elif k == "branches":
                if v.startswith("[") and v.endswith("]"):
                    current.branches = [_clean_scalar(x) for x in v[1:-1].split(",") if x.strip()]
                elif v:
                    current.branches = [v]

    if current is not None:
        rules.append(current)
    return [r for r in rules if r.job]


def lint_workflow(
    workflow: ParsedWorkflow,
    policy_rules: list[PolicyRule] | None = None,
    *,
    today: dt.date | None = None,
) -> list[LintFinding]:
    """Run deterministic SoftFail CI policy checks against a parsed workflow."""
    findings: list[LintFinding] = []
    rules = policy_rules or []
    rule_by_job = {r.job: r for r in rules}
    ref_date = today or dt.date.today()

    for job_id, job in workflow.jobs.items():
        # AF001: Unsupported native allow-failure key in GitHub Actions YAML
        if job.allow_failure_raw is not None:
            findings.append(
                LintFinding(
                    code="AF001",
                    severity="error",
                    file=workflow.path,
                    line=job.line,
                    job=job_id,
                    message=(
                        f"Job '{job_id}' defines 'allow-failure: {job.allow_failure_raw}', which GitHub Actions "
                        "does not natively accept in workflow YAML (actions/runner#2347)."
                    ),
                    fix=(
                        "Move this job into allow-failure.yml and pair with SoftFail CI gate + "
                        "check-run neutralizer."
                    ),
                )
            )

        # AF002: Silent continue-on-error: true without policy tracking
        if job.continue_on_error and job.continue_on_error.lower() in ("true", "1"):
            if job_id not in rule_by_job:
                findings.append(
                    LintFinding(
                        code="AF002",
                        severity="warning",
                        file=workflow.path,
                        line=job.line,
                        job=job_id,
                        message=(
                            f"Job '{job_id}' uses 'continue-on-error: true' without an allow-failure.yml entry. "
                            "GitHub reports the job as green even when steps fail, hiding regressions."
                        ),
                        fix=(
                            f"Register '{job_id}' in allow-failure.yml with owner + expires date and emit a "
                            "neutral check-run via softfail-gate."
                        ),
                    )
                )

        # AF005: Matrix job in allow-failure with default fail-fast: true
        if job.has_matrix and job_id in rule_by_job and job.fail_fast != "false":
            findings.append(
                LintFinding(
                    code="AF005",
                    severity="warning",
                    file=workflow.path,
                    line=job.line,
                    job=job_id,
                    message=(
                        f"Matrix job '{job_id}' is marked allow-failure without 'strategy.fail-fast: false'. "
                        "One soft-failing matrix cell will cancel sibling matrix runs."
                    ),
                    fix="Set 'strategy: { fail-fast: false }' on this matrix job.",
                )
            )

    # Policy-level checks
    for rule in rules:
        if rule.job not in workflow.jobs:
            findings.append(
                LintFinding(
                    code="AF003",
                    severity="error",
                    file=workflow.path,
                    line=1,
                    job=rule.job,
                    message=f"Policy rule references unknown job '{rule.job}' not found in '{workflow.path}'.",
                    fix="Update job ID in allow-failure.yml to match an active workflow job key.",
                )
            )
        if not rule.expires:
            findings.append(
                LintFinding(
                    code="AF004",
                    severity="info",
                    file="allow-failure.yml",
                    line=1,
                    job=rule.job,
                    message=f"Allow-failure rule for '{rule.job}' has no 'expires' date (flaky tests may stay soft-failed indefinitely).",
                    fix="Add 'expires: YYYY-MM-DD' to review quarantine rules on schedule.",
                )
            )
        else:
            try:
                exp = dt.date.fromisoformat(rule.expires)
                if exp < ref_date:
                    findings.append(
                        LintFinding(
                            code="AF004",
                            severity="warning",
                            file="allow-failure.yml",
                            line=1,
                            job=rule.job,
                            message=f"Allow-failure rule for '{rule.job}' expired on {rule.expires}.",
                            fix="Either fix the underlying test and remove the rule, or renew the expiry date.",
                        )
                    )
            except ValueError:
                findings.append(
                    LintFinding(
                        code="AF004",
                        severity="error",
                        file="allow-failure.yml",
                        line=1,
                        job=rule.job,
                        message=f"Invalid ISO date '{rule.expires}' in allow-failure rule for '{rule.job}'.",
                        fix="Use YYYY-MM-DD format (e.g. 2027-03-01).",
                    )
                )

    # AF006: Missing checks: write permission when policy rules exist
    if rules and workflow.permissions_checks != "write":
        findings.append(
            LintFinding(
                code="AF006",
                severity="info",
                file=workflow.path,
                line=1,
                job="*",
                message="Workflow does not declare 'permissions: checks: write'; neutral check-run posting requires it.",
                fix="Add 'permissions: { contents: read, checks: write }' to the softfail-gate job.",
            )
        )

    return findings


def classify_outcomes(
    outcomes: dict[str, str],
    policy_rules: list[PolicyRule],
) -> dict[str, Any]:
    """Evaluate job results against allow-failure rules to compute PR gate & neutral checks."""
    allowed = {r.job: r for r in policy_rules}
    rows: list[dict[str, Any]] = []
    hard_failures: list[str] = []
    soft_failures: list[str] = []

    for job_id, raw_result in outcomes.items():
        res = raw_result.lower().strip()
        is_allowed = job_id in allowed
        if res == "success":
            conclusion = "success"
            status_label = "PASS"
        elif res == "skipped":
            conclusion = "skipped"
            status_label = "SKIPPED"
        elif res in ("failure", "timed_out", "cancelled"):
            if is_allowed:
                conclusion = "neutral"
                status_label = "ALLOW_FAILURE (NEUTRAL)"
                soft_failures.append(job_id)
            else:
                conclusion = "failure"
                status_label = "HARD_FAILURE"
                hard_failures.append(job_id)
        else:
            conclusion = "neutral" if is_allowed else "failure"
            status_label = "ALLOW_FAILURE (NEUTRAL)" if is_allowed else "HARD_FAILURE"
            (soft_failures if is_allowed else hard_failures).append(job_id)

        rows.append(
            {
                "job": job_id,
                "raw_result": res,
                "allow_failure": is_allowed,
                "check_conclusion": conclusion,
                "status": status_label,
                "reason": allowed[job_id].reason if is_allowed else "",
                "expires": allowed[job_id].expires if is_allowed else "",
            }
        )

    gate_conclusion = "failure" if hard_failures else "success"
    md_lines = [
        "## SoftFail CI Policy Gate Summary",
        "",
        f"- **PR Gate Conclusion:** `{gate_conclusion.upper()}`",
        f"- **Hard Failures:** {len(hard_failures)}",
        f"- **Allowed Failures (Neutralized):** {len(soft_failures)}",
        "",
        "| Job | Raw Result | Policy | Check Conclusion | Reason | Expires |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        policy_tag = "allow-failure" if row["allow_failure"] else "required"
        md_lines.append(
            f"| `{row['job']}` | `{row['raw_result']}` | {policy_tag} | `{row['check_conclusion']}` | "
            f"{row['reason'] or '-'} | {row['expires'] or '-'} |"
        )

    return {
        "gate_conclusion": gate_conclusion,
        "exit_code": 1 if hard_failures else 0,
        "hard_failures": hard_failures,
        "soft_failures": soft_failures,
        "jobs": rows,
        "summary_markdown": "\n".join(md_lines) + "\n",
    }


def generate_policy_yaml(allow_jobs: list[str], *, expires: str = "2027-06-30") -> str:
    lines = [
        "# SoftFail CI — GitHub Actions allow-failure policy manifest",
        "# Generated by IronPebble Labs SoftFail CI (MIT License)",
        "version: 1",
        "allow_failure:",
    ]
    for job in allow_jobs:
        lines.extend(
            [
                f"  - job: {job}",
                "    reason: Non-blocking flaky or experimental check (surfaces as neutral check-run)",
                "    owner: ci-maintainers",
                f"    expires: {expires}",
            ]
        )
    return "\n".join(lines) + "\n"


def generate_gate_workflow(workflow: ParsedWorkflow, allow_jobs: list[str]) -> str:
    all_jobs = list(workflow.jobs.keys()) or ["build", "test", *allow_jobs]
    needs_list = ", ".join(all_jobs)
    return f"""# Add this gate job to '{workflow.path}' and set ONLY 'SoftFail CI Gate' as your required branch check.
  softfail-gate:
    name: SoftFail CI Gate
    needs: [{needs_list}]
    if: always()
    runs-on: ubuntu-latest
    permissions:
      contents: read
      checks: write
    steps:
      - uses: actions/checkout@v4
      - name: Evaluate allow-failure policy & neutralize soft failures
        uses: ./action
        with:
          policy-file: allow-failure.yml
          needs-json: ${{{{ toJSON(needs) }}}}
          github-token: ${{{{ secrets.GITHUB_TOKEN }}}}
"""


def _run_self_test() -> int:
    sample_wf = """name: CI
on: [pull_request]
jobs:
  unit-tests:
    runs-on: ubuntu-latest
    steps:
      - run: pytest
  nightly-compat:
    runs-on: ubuntu-latest
    allow-failure: true
    strategy:
      matrix:
        os: [ubuntu-22.04, ubuntu-24.04]
    steps:
      - run: ./run-compat.sh
  flaky-e2e:
    runs-on: ubuntu-latest
    continue-on-error: true
    steps:
      - run: ./e2e.sh
"""
    sample_policy = """version: 1
allow_failure:
  - job: nightly-compat
    reason: Upstream nightly breakage tracking
    owner: platform-team
    expires: 2026-01-01
"""
    wf = parse_workflow_yaml(sample_wf, path=".github/workflows/ci.yml")
    assert set(wf.jobs.keys()) == {"unit-tests", "nightly-compat", "flaky-e2e"}
    rules = parse_policy_yaml(sample_policy)
    assert len(rules) == 1 and rules[0].job == "nightly-compat"

    findings = lint_workflow(wf, rules, today=dt.date(2026, 12, 17))
    codes = {f.code for f in findings}
    assert {"AF001", "AF002", "AF004", "AF005", "AF006"}.issubset(codes), f"Missing codes: {codes}"

    decision = classify_outcomes(
        {"unit-tests": "success", "nightly-compat": "failure"},
        rules,
    )
    assert decision["gate_conclusion"] == "success"
    assert decision["exit_code"] == 0
    assert decision["soft_failures"] == ["nightly-compat"]

    hard_decision = classify_outcomes(
        {"unit-tests": "failure", "nightly-compat": "failure"},
        rules,
    )
    assert hard_decision["gate_conclusion"] == "failure"
    assert hard_decision["exit_code"] == 1
    assert hard_decision["hard_failures"] == ["unit-tests"]

    print("SELF_TEST_OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="softfail-ci",
        description="SoftFail CI — GitHub Actions allow-failure policy linter, classifier, and generator.",
    )
    parser.add_argument("--self-test", action="store_true", help="Run built-in smoke verification tests.")
    sub = parser.add_subparsers(dest="command")

    p_lint = sub.add_parser("lint", help="Lint a GitHub Actions workflow YAML against allow-failure.yml")
    p_lint.add_argument("workflow", type=Path, help="Path to workflow YAML file or directory")
    p_lint.add_argument("--policy", type=Path, default=None, help="Optional allow-failure.yml policy path")
    p_lint.add_argument("--format", choices=["text", "json"], default="text")

    p_gen = sub.add_parser("generate", help="Generate allow-failure.yml and softfail-gate job snippet")
    p_gen.add_argument("workflow", type=Path, help="Path to workflow YAML file")
    p_gen.add_argument("--allow", required=True, help="Comma-separated job IDs to mark allow-failure")
    p_gen.add_argument("--expires", default="2027-06-30", help="ISO expiry date (YYYY-MM-DD)")

    p_cls = sub.add_parser("classify", help="Evaluate job outcomes JSON against allow-failure.yml")
    p_cls.add_argument("--policy", type=Path, required=True, help="Path to allow-failure.yml")
    p_cls.add_argument("--results", required=True, help="JSON string or file path mapping job_id -> result")
    p_cls.add_argument("--markdown-out", type=Path, default=None, help="Optional path to write Markdown summary")

    args = parser.parse_args(argv)
    if args.self_test:
        return _run_self_test()

    if args.command == "lint":
        target: Path = args.workflow
        files = sorted(target.glob("*.y*ml")) if target.is_dir() else [target]
        rules = parse_policy_yaml(args.policy.read_text(encoding="utf-8")) if args.policy and args.policy.exists() else []
        all_findings: list[LintFinding] = []
        for fpath in files:
            wf = parse_workflow_yaml(fpath.read_text(encoding="utf-8"), path=str(fpath))
            all_findings.extend(lint_workflow(wf, rules))
        if args.format == "json":
            print(json.dumps([asdict(f) for f in all_findings], indent=2))
        else:
            if not all_findings:
                print("OK: Zero allow-failure policy issues found.")
            for f in all_findings:
                print(f"[{f.severity.upper()}] {f.code} {f.file}:{f.line} ({f.job}) — {f.message}")
                print(f"  Fix: {f.fix}")
        return 1 if any(f.severity == "error" for f in all_findings) else 0

    if args.command == "generate":
        wf = parse_workflow_yaml(args.workflow.read_text(encoding="utf-8"), path=str(args.workflow))
        allow_jobs = [j.strip() for j in args.allow.split(",") if j.strip()]
        print("=== allow-failure.yml ===")
        print(generate_policy_yaml(allow_jobs, expires=args.expires))
        print("=== softfail-gate job snippet ===")
        print(generate_gate_workflow(wf, allow_jobs))
        return 0

    if args.command == "classify":
        rules = parse_policy_yaml(args.policy.read_text(encoding="utf-8"))
        raw = args.results
        if Path(raw).exists():
            outcomes = json.loads(Path(raw).read_text(encoding="utf-8"))
        else:
            outcomes = json.loads(raw)
        res = classify_outcomes(outcomes, rules)
        if args.markdown_out:
            args.markdown_out.write_text(res["summary_markdown"], encoding="utf-8")
        print(json.dumps(res, indent=2))
        return int(res["exit_code"])

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
