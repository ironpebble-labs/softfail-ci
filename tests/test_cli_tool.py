"""Unit and CLI tests for SoftFail CI Stage-1 open-source utility."""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("softfail_cli_tool", ROOT / "cli_tool.py")
assert SPEC and SPEC.loader
cli_tool = importlib.util.module_from_spec(SPEC)
sys.modules["softfail_cli_tool"] = cli_tool
SPEC.loader.exec_module(cli_tool)


def test_self_test_flag() -> None:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "cli_tool.py"), "--self-test"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "SELF_TEST_OK" in proc.stdout


def test_lint_detects_all_rules() -> None:
    wf_yaml = """name: Matrix CI
on: [pull_request]
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - run: make
  nightly:
    runs-on: ubuntu-latest
    allow-failure: true
    strategy:
      matrix:
        distro: [ubuntu-22, ubuntu-24]
    steps:
      - run: make test-nightly
  untracked-soft:
    runs-on: ubuntu-latest
    continue-on-error: true
    steps:
      - run: make flaky
"""
    policy_yaml = """version: 1
allow_failure:
  - job: nightly
    reason: Nightly upstream drift
    owner: platform
    expires: 2026-01-15
  - job: ghost-job
    reason: Renamed last quarter
"""
    wf = cli_tool.parse_workflow_yaml(wf_yaml, path=".github/workflows/ci.yml")
    rules = cli_tool.parse_policy_yaml(policy_yaml)
    findings = cli_tool.lint_workflow(wf, rules, today=dt.date(2026, 12, 17))
    codes = {f.code for f in findings}
    assert {"AF001", "AF002", "AF003", "AF004", "AF005", "AF006"}.issubset(codes)


def test_clean_example_workflow_has_zero_errors() -> None:
    wf = cli_tool.parse_workflow_yaml(
        (ROOT / "examples" / "softfail-example.yml").read_text(encoding="utf-8"),
        path="examples/softfail-example.yml",
    )
    rules = [cli_tool.PolicyRule(job="nightly-compat", reason="nightly", owner="ci", expires="2027-06-30")]
    findings = cli_tool.lint_workflow(wf, rules, today=dt.date(2026, 12, 17))
    assert findings == []


def test_classify_outcomes_neutralizes_soft_and_blocks_hard() -> None:
    rules = [cli_tool.PolicyRule(job="nightly-compat", reason="upstream", owner="ci", expires="2027-06-30")]
    ok_res = cli_tool.classify_outcomes(
        {"unit-tests": "success", "nightly-compat": "failure"},
        rules,
    )
    assert ok_res["gate_conclusion"] == "success"
    assert ok_res["exit_code"] == 0
    assert ok_res["soft_failures"] == ["nightly-compat"]
    assert "| `nightly-compat` | `failure` | allow-failure | `neutral` |" in ok_res["summary_markdown"]

    fail_res = cli_tool.classify_outcomes(
        {"unit-tests": "failure", "nightly-compat": "failure"},
        rules,
    )
    assert fail_res["gate_conclusion"] == "failure"
    assert fail_res["exit_code"] == 1
    assert fail_res["hard_failures"] == ["unit-tests"]


def test_node_neutralizer_action_evaluates_correctly() -> None:
    node_bin = shutil.which("node")
    assert node_bin, "node executable required to test action/neutralize.mjs"
    needs = json.dumps(
        {
            "unit-tests": {"result": "success"},
            "nightly-compat": {"result": "failure"},
        }
    )
    env = dict(os.environ)
    env["SOFTFAIL_POLICY_FILE"] = str(ROOT / "allow-failure.yml")
    env["SOFTFAIL_NEEDS_JSON"] = needs
    env.pop("GITHUB_TOKEN", None)
    env.pop("GITHUB_STEP_SUMMARY", None)
    env.pop("GITHUB_OUTPUT", None)
    proc = subprocess.run(
        [node_bin, str(ROOT / "action" / "neutralize.mjs")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "PR Gate Conclusion:" in proc.stdout
    assert "SUCCESS" in proc.stdout
