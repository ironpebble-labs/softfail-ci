# SoftFail CI — GitHub Actions `allow-failure` Policy Layer & YAML Linter

**2-Minute Walkthrough Video (8 Chapters):** [How to Allow Failure in GitHub Actions Without Breaking Branch Protection](https://youtu.be/TR9TdKx6Pt0)

**By IronPebble Labs** · MIT License (Stage-1 Open-Source Utility)

GitHub Actions still lacks native job-level `allow-failure: true` semantics ([actions/runner#2347](https://github.com/actions/runner/issues/2347)). Using `continue-on-error: true` turns failed jobs green and hides regressions, while omitting it blocks PR merges on flaky or experimental matrix jobs.

**SoftFail CI** solves this with a clean, declarative policy layer:
1. **`allow-failure.yml`** — Declare non-blocking jobs with explicit `reason`, `owner`, and `expires` dates so flaky quarantines never rot silently.
2. **YAML Policy Linter (`cli_tool.py`)** — Zero-dependency Python 3 CLI catching 6 common GitHub Actions failure-handling pitfalls (`AF001`–`AF006`).
3. **Neutral Check-Run Action (`action/`)** — Zero-dependency Node 20 composite action that aggregates `needs` outcomes into a single required **SoftFail CI Gate** check and publishes `conclusion: "neutral"` Check Runs + a Job Summary table for allowed failures.
4. **Interactive Browser Studio (`app/index.html`)** — Zero-backend client-side YAML linter, PR previewer, and policy generator.

---

## Quickstart (CLI)

```bash
# 1. Verify installation
python cli_tool.py --self-test

# 2. Lint your workflows against allow-failure.yml
python cli_tool.py lint examples/softfail-example.yml --policy allow-failure.yml

# 3. Generate allow-failure.yml and a softfail-gate job snippet
python cli_tool.py generate .github/workflows/ci.yml --allow nightly-compat,flaky-e2e

# 4. Evaluate job outcomes deterministically
python cli_tool.py classify --policy allow-failure.yml --results '{"unit-tests":"success","nightly-compat":"failure"}'
```

## Lint Rules Included

| Code | Severity | What It Catches |
| --- | --- | --- |
| `AF001` | error | Native unsupported `allow-failure:` key inside workflow YAML |
| `AF002` | warning | Untracked `continue-on-error: true` hiding failures behind a green check |
| `AF003` | error | Stale or mistyped job ID in `allow-failure.yml` |
| `AF004` | info/warn/error | Missing, expired, or invalid `expires` date on quarantine rules |
| `AF005` | warning | Allow-failure matrix job missing `strategy.fail-fast: false` |
| `AF006` | info | Workflow missing `permissions: checks: write` for neutral check-runs |

---

## Upgrade to SoftFail CI Pro Bundle ($19 One-Time)

Need production-ready monorepo governance out of the box? The **SoftFail CI Pro Bundle** includes:
- Production reusable gate workflow (`reusable-allow-failure-gate.yml`) with branch-scoped rules & matrix-pattern matching
- Weekly flaky-quarantine expiry audit workflow (`flaky-quarantine-expiry.yml`)
- Multi-workflow & Branch Ruleset Auditor (`audit_required_checks.py`) with Markdown, JSON, and GitHub Code Scanning **SARIF** output
- GitHub Repository Ruleset Migration Generator (`generate_ruleset_migration.py`)
- JSON Schema (`allow-failure-policy.schema.json`) for VS Code / JetBrains autocomplete
- Monorepo, Snapd-style multi-distro matrix, and security-advisory example packs + Migration Playbook

**Try the live browser studio & get the Pro Bundle ($19 one-time):**
https://ironpebblelabs.com/p/softfail-ci

---

## License & Support

MIT License — see `LICENSE`. Async support via GitHub Issues or `support@ironpebblelabs.com`.

<!-- AVE-MKT-README-START -->
## Turn the softfail-ci README into a proof-and-routing section with a CI Guardrails cross-link

## Why this exists

GitHub Actions has no first-class "allowed to fail" state for a job. The upstream request for something like `allow-failure` has 1,468 👍. That number shows how many people want the feature; it is not an endorsement of this project.

The common workaround is `continue-on-error`. It makes a failing job stop affecting the run's outcome, so a real breakage can quietly turn into a green check. SoftFail CI exists to keep two questions separate:

| Question | Why it matters |
|---|---|
| Did the job fail? | You still want to see the failure. |
| Should the merge be blocked? | Not every failure should gate a PR. |

## Learn more

- 📖 Walkthrough: [How to Add Real allow-failure to GitHub Actions (Without Hiding Bugs Behind continue-on-error)](https://dev.to/ironpebblelabs/how-to-add-real-allow-failure-to-github-actions-without-hiding-bugs-behind-continue-on-error-2jeb)
- 🔍 Source: everything in this repository is MIT-licensed. Read it before you adopt it.
- 🧰 Paid package ($19): [ironpebblelabs.com/p/softfail-ci](https://ironpebblelabs.com/p/softfail-ci)

## Related CI guardrail

If you also run Terraform or OpenTofu in CI, see [PlanExclude](https://github.com/ironpebble
<!-- AVE-MKT-README-END -->

<!-- AVE-ASTRA2-INSTALL-START -->
## Verified 1-Line GitHub Actions Pin (`v1.0.0`)

```yaml
- name: SoftFail Policy Gate
  if: always()
  uses: ironpebble-labs/softfail-ci@v1.0.0
  with:
    policy: .github/allow-failure-policy.yml
    job-name: ${{ github.job }}
```
- **Expected Output:** Active quarantined flakes post a visible `NEUTRAL` Check-Run (merge unblocked); expired quarantines exit `1` fail-closed.
- **Pro Outcome Pack ($19 one-time via Polar or Gumroad):** Check-Run neutralizer Action + expiry cron + branch ruleset migration scripts — https://ironpebblelabs.com/p/softfail-ci?src=github_readme
<!-- AVE-ASTRA2-INSTALL-END -->

## Live Executable Proof, PyPI CLI & Interactive Sandbox

- **Live Verified GitHub Actions Run:** [Run #50170027970](https://github.com/ironpebble-labs/softfail-ci/actions/runs/50170027970) — `required-unit-tests` **Success**, `demo-flaky-e2e` **Failure** (intentional), `softfail-gate` (`ironpebble-labs/softfail-ci@v1.0.0`) **Success**, and published check-run `allow-failure: demo-flaky-e2e` **Neutral** (expires `2027-06-30`).
- **Install CLI from PyPI:** `pip install softfail-ci` ([PyPI Package](https://pypi.org/project/softfail-ci/))
- **Try in Browser (Zero Signup):** [Live SoftFail CI YAML Linter Sandbox](https://ironpebblelabs.com/examples/softfail-ci?src=github_readme)
- **Canonical Before/After Workflow & Policy:** See [`.github/allow-failure.yml`](.github/allow-failure.yml) + [`examples/softfail-demo-workflow.yml`](examples/softfail-demo-workflow.yml) (where `required-unit-tests` passes, `demo-flaky-e2e` exits `1`, and `softfail-gate` via `ironpebble-labs/softfail-ci@v1.0.0` posts a visible `NEUTRAL` check-run + PR summary instead of a fake green checkmark).
- **Inspect Free MIT vs. $19 Pro Kit (Org-Wide Reusable Workflows, Expiry Cron & Branch Ruleset Auditor):** [ironpebblelabs.com/p/softfail-ci](https://ironpebblelabs.com/p/softfail-ci?src=github_readme)

```text
OK: Zero allow-failure policy issues found.
```
