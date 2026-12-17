# SoftFail CI — GitHub Actions `allow-failure` Policy Layer & YAML Linter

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
