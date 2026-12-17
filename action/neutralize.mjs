#!/usr/bin/env node
/**
 * SoftFail CI — Check-Run Neutralizer (Node 20+, zero dependencies)
 * Evaluates GitHub Actions `needs` context against `allow-failure.yml`,
 * publishes `conclusion: "neutral"` Check Runs for designated soft-failed jobs,
 * writes a structured Job Summary, and exits 0 unless a required job failed.
 *
 * MIT License — IronPebble Labs
 */

import fs from "node:fs";

export function parsePolicyYaml(text) {
  const rules = [];
  let current = null;
  let inList = false;

  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.replace(/\s+#.*$/, "").trim();
    if (!line || line.startsWith("#")) continue;
    if (line === "allow_failure:" || line === "allow-failure:" || line === "jobs:") {
      inList = true;
      continue;
    }
    if (line.startsWith("- ")) {
      inList = true;
      if (current) rules.push(current);
      const body = line.slice(2).trim();
      if (body.startsWith("job:")) {
        current = { job: stripQuotes(body.slice(4)), reason: "", owner: "", expires: "" };
      } else {
        current = { job: stripQuotes(body), reason: "", owner: "", expires: "" };
      }
      continue;
    }
    if (inList && current && line.includes(":")) {
      const idx = line.indexOf(":");
      const key = line.slice(0, idx).trim().replace(/-/g, "_");
      const val = stripQuotes(line.slice(idx + 1));
      if (["job", "reason", "owner", "expires"].includes(key)) {
        current[key] = val;
      }
    }
  }
  if (current) rules.push(current);
  return rules.filter((r) => r.job);
}

function stripQuotes(s) {
  const t = String(s || "").trim();
  if (t.length >= 2 && ((t[0] === '"' && t.at(-1) === '"') || (t[0] === "'" && t.at(-1) === "'"))) {
    return t.slice(1, -1);
  }
  return t;
}

export function evaluateNeeds(needsObj, rules) {
  const ruleMap = new Map(rules.map((r) => [r.job, r]));
  const hardFailures = [];
  const softFailures = [];
  const rows = [];

  for (const [jobId, info] of Object.entries(needsObj || {})) {
    const rawResult = String(info?.result ?? info ?? "unknown").toLowerCase();
    const rule = ruleMap.get(jobId);
    let conclusion = "success";
    let status = "PASS";

    if (rawResult === "success") {
      conclusion = "success";
      status = "PASS";
    } else if (rawResult === "skipped") {
      conclusion = "skipped";
      status = "SKIPPED";
    } else if (rule) {
      conclusion = "neutral";
      status = "ALLOW_FAILURE";
      softFailures.push({ job: jobId, rawResult, rule });
    } else {
      conclusion = "failure";
      status = "HARD_FAILURE";
      hardFailures.push({ job: jobId, rawResult });
    }

    rows.push({
      job: jobId,
      rawResult,
      policy: rule ? "allow-failure" : "required",
      conclusion,
      status,
      reason: rule?.reason || "",
      expires: rule?.expires || "",
    });
  }

  return {
    gateConclusion: hardFailures.length > 0 ? "failure" : "success",
    hardFailures,
    softFailures,
    rows,
  };
}

async function createNeutralCheckRun({ apiUrl, repo, sha, token, prefix, item, runUrl }) {
  const name = `${prefix}: ${item.job}`;
  const res = await fetch(`${apiUrl}/repos/${repo}/check-runs`, {
    method: "POST",
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "X-GitHub-Api-Version": "2022-11-28",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      name,
      head_sha: sha,
      status: "completed",
      conclusion: "neutral",
      details_url: runUrl || undefined,
      output: {
        title: `Allowed failure in '${item.job}' (${item.rawResult})`,
        summary: [
          `Job **\`${item.job}\`** ended with \`${item.rawResult}\`, neutralized by \`allow-failure.yml\`.`,
          item.rule.reason ? `- **Reason:** ${item.rule.reason}` : "",
          item.rule.owner ? `- **Owner:** ${item.rule.owner}` : "",
          item.rule.expires ? `- **Expires:** ${item.rule.expires}` : "",
          runUrl ? `- **Workflow Run:** ${runUrl}` : "",
        ]
          .filter(Boolean)
          .join("\n"),
      },
    }),
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`GitHub check-runs API ${res.status}: ${body.slice(0, 300)}`);
  }
}

async function main() {
  const policyPath = process.env.SOFTFAIL_POLICY_FILE || "allow-failure.yml";
  const needsRaw = process.env.SOFTFAIL_NEEDS_JSON || "{}";
  const prefix = process.env.SOFTFAIL_CHECK_PREFIX || "allow-failure";

  const policyText = fs.existsSync(policyPath) ? fs.readFileSync(policyPath, "utf8") : "";
  const rules = parsePolicyYaml(policyText);
  const needsObj = JSON.parse(needsRaw);
  const result = evaluateNeeds(needsObj, rules);

  const summaryLines = [
    "## SoftFail CI Policy Gate",
    "",
    `- **PR Gate Conclusion:** \`${result.gateConclusion.toUpperCase()}\``,
    `- **Hard Failures:** ${result.hardFailures.length}`,
    `- **Neutralized Allow-Failures:** ${result.softFailures.length}`,
    "",
    "| Job | Raw Result | Policy | Check Conclusion | Reason | Expires |",
    "| --- | --- | --- | --- | --- | --- |",
    ...result.rows.map(
      (r) =>
        `| \`${r.job}\` | \`${r.rawResult}\` | ${r.policy} | \`${r.conclusion}\` | ${r.reason || "-"} | ${r.expires || "-"} |`
    ),
    "",
  ];
  const summaryMd = summaryLines.join("\n");

  if (process.env.GITHUB_STEP_SUMMARY) {
    fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, summaryMd, "utf8");
  }
  if (process.env.GITHUB_OUTPUT) {
    fs.appendFileSync(
      process.env.GITHUB_OUTPUT,
      [
        `gate_conclusion=${result.gateConclusion}`,
        `soft_failures=${result.softFailures.map((x) => x.job).join(",")}`,
        `hard_failures=${result.hardFailures.map((x) => x.job).join(",")}`,
      ].join("\n") + "\n",
      "utf8"
    );
  }

  const token = process.env.GITHUB_TOKEN || "";
  const repo = process.env.GITHUB_REPOSITORY || "";
  const sha = process.env.GITHUB_SHA || "";
  const apiUrl = (process.env.GITHUB_API_URL || "https://api.github.com").replace(/\/$/, "");
  const serverUrl = (process.env.GITHUB_SERVER_URL || "https://github.com").replace(/\/$/, "");
  const runId = process.env.GITHUB_RUN_ID || "";
  const runUrl = repo && runId ? `${serverUrl}/${repo}/actions/runs/${runId}` : "";

  if (token && repo && sha && result.softFailures.length > 0) {
    for (const item of result.softFailures) {
      await createNeutralCheckRun({ apiUrl, repo, sha, token, prefix, item, runUrl });
    }
  }

  console.log(summaryMd);
  if (result.hardFailures.length > 0) {
    console.error(
      `SoftFail CI Gate FAILED due to required job(s): ${result.hardFailures.map((x) => x.job).join(", ")}`
    );
    process.exit(1);
  }
}

if (import.meta.url === `file://${process.argv[1]}` || process.argv[1]?.endsWith("neutralize.mjs")) {
  main().catch((err) => {
    console.error(err);
    process.exit(1);
  });
}
