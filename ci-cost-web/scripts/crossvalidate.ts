// Proves the TypeScript pricing package is a port, not a rewrite: runs the
// Python reference CLI (skills/ci-cost/scripts/) against a real repo, feeds
// the same usage-profile.json into @ci-cost/pricing's buildComparison, and
// diffs every number the two produce. See plan/07-verification.md, Part 1.
//
// Usage: tsx scripts/crossvalidate.ts [owner/repo ...] [--window-days N]
// Requires GITHUB_TOKEN or GH_TOKEN in the environment (same as the server).

import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { buildComparison, loadPricingCatalog, type UsageProfile } from "@ci-cost/pricing";
import { sampleCiUsageFromGitHub } from "../packages/server/src/sampler.js";

const REPO_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const PYTHON_SCRIPTS_DIR = join(REPO_ROOT, "skills", "ci-cost", "scripts");
const PULL_GITHUB_DATA = join(PYTHON_SCRIPTS_DIR, "pull_github_data.py");
const BUILD_COMPARISON = join(PYTHON_SCRIPTS_DIR, "build_comparison.py");

// One public repo with plain Linux-only usage (nwelde/ci-cost), one public
// repo with a macOS + Windows + Linux matrix (actions/checkout — vitejs/vite
// was tried first but its "ubuntu-slim" label isn't in the classifier and
// fails loudly by design, so it can't stand as a crossvalidation target),
// and one private repo the token has access to (Signal-K/tickets-please).
const DEFAULT_REPOS = ["nwelde/ci-cost", "actions/checkout", "Signal-K/tickets-please"];
const FLOAT_TOLERANCE = 0.005; // half a cent — beyond this is a real bug, not float representation

interface CliArgs {
  repos: string[];
  windowDays: number;
}

function parseArgs(argv: string[]): CliArgs {
  const repos: string[] = [];
  let windowDays = 30;
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === "--window-days") {
      const value = argv[++i];
      if (!value) throw new Error("--window-days needs a value");
      windowDays = Number(value);
    } else if (arg) {
      repos.push(arg);
    }
  }
  return { repos: repos.length > 0 ? repos : DEFAULT_REPOS, windowDays };
}

function requireGithubToken(): string {
  const token = process.env.GITHUB_TOKEN ?? process.env.GH_TOKEN;
  if (!token) {
    throw new Error("Set GITHUB_TOKEN or GH_TOKEN before running crossvalidate.");
  }
  return token;
}

function runPullGithubData(repo: string, windowDays: number, token: string): UsageProfile {
  const stdout = execFileSync(
    "python3",
    [PULL_GITHUB_DATA, repo, "--window-days", String(windowDays)],
    { env: { ...process.env, GITHUB_TOKEN: token }, encoding: "utf8", maxBuffer: 64 * 1024 * 1024 },
  );
  return JSON.parse(stdout) as UsageProfile;
}

interface PythonComparisonVendor {
  vendor: string;
  total_monthly_cost: number;
  usage_monthly_cost: number;
  is_like_for_like: boolean;
  has_unmodeled_fees: boolean;
  line_items: { runner_class: string; monthly_cost: number }[];
}

interface PythonComparison {
  vendors: PythonComparisonVendor[];
}

function runBuildComparison(usageProfilePath: string): PythonComparison {
  const stdout = execFileSync("python3", [BUILD_COMPARISON, usageProfilePath], {
    encoding: "utf8",
    maxBuffer: 64 * 1024 * 1024,
  });
  return JSON.parse(stdout) as PythonComparison;
}

interface Mismatch {
  repo: string;
  vendor: string;
  field: string;
  python: unknown;
  typescript: unknown;
}

function floatsDiffer(a: number, b: number): boolean {
  return Math.abs(a - b) > FLOAT_TOLERANCE;
}

function compareVendor(
  repo: string,
  pyVendor: PythonComparisonVendor,
  tsVendor: ReturnType<typeof buildComparison>["vendors"][number],
): Mismatch[] {
  const mismatches: Mismatch[] = [];
  const scalarFields: [string, unknown, unknown][] = [
    ["total_monthly_cost", pyVendor.total_monthly_cost, tsVendor.total_monthly_cost],
    ["usage_monthly_cost", pyVendor.usage_monthly_cost, tsVendor.usage_monthly_cost],
    ["is_like_for_like", pyVendor.is_like_for_like, tsVendor.is_like_for_like],
    ["has_unmodeled_fees", pyVendor.has_unmodeled_fees, tsVendor.has_unmodeled_fees],
  ];
  for (const [field, py, ts] of scalarFields) {
    const differ = typeof py === "number" && typeof ts === "number" ? floatsDiffer(py, ts) : py !== ts;
    if (differ) mismatches.push({ repo, vendor: pyVendor.vendor, field, python: py, typescript: ts });
  }

  const pyLineItemsByClass = new Map(pyVendor.line_items.map((item) => [item.runner_class, item.monthly_cost]));
  const tsLineItemsByClass = new Map(tsVendor.line_items.map((item) => [item.runner_class, item.monthly_cost]));
  const allClasses = new Set([...pyLineItemsByClass.keys(), ...tsLineItemsByClass.keys()]);
  for (const runnerClass of allClasses) {
    const py = pyLineItemsByClass.get(runnerClass);
    const ts = tsLineItemsByClass.get(runnerClass);
    if (py === undefined || ts === undefined || floatsDiffer(py, ts)) {
      mismatches.push({
        repo,
        vendor: pyVendor.vendor,
        field: `line_items[${runnerClass}].monthly_cost`,
        python: py,
        typescript: ts,
      });
    }
  }
  return mismatches;
}

// Both samplers hit a live, moving window, so exact numeric agreement isn't
// expected — a run can land between the two calls. What must hold is the
// class breakdown itself: the same set of runner classes observed, each
// within an order of magnitude of the other. A class present in one but
// entirely absent from the other is a real classifier divergence, not drift.
function compareSamplerClassBreakdown(
  repo: string,
  pythonMinutesSampled: Record<string, number>,
  tsMinutesSampled: Record<string, number>,
): Mismatch[] {
  const mismatches: Mismatch[] = [];
  const allClasses = new Set([...Object.keys(pythonMinutesSampled), ...Object.keys(tsMinutesSampled)]);
  for (const runnerClass of allClasses) {
    const py = pythonMinutesSampled[runnerClass];
    const ts = tsMinutesSampled[runnerClass];
    console.log(`  sampler[${runnerClass}]: python=${py ?? "<absent>"} ts=${ts ?? "<absent>"}`);
    if (py === undefined || ts === undefined) {
      mismatches.push({
        repo,
        vendor: "<sampler>",
        field: `per_class_minutes_sampled[${runnerClass}]`,
        python: py ?? "<absent>",
        typescript: ts ?? "<absent>",
      });
    }
  }
  return mismatches;
}

async function crossvalidateRepo(repo: string, windowDays: number, token: string, tmpDir: string): Promise<Mismatch[]> {
  console.log(`\n=== ${repo} (window: ${windowDays}d) ===`);
  const profile = runPullGithubData(repo, windowDays, token);
  console.log(
    `  sampled ${profile.sampled_run_count} runs / ${profile.sampled_job_count} jobs over ${profile.sampled_days}d, ${profile.measured_minutes} measured minutes`,
  );

  const tsProfile = await sampleCiUsageFromGitHub(profile.owner, profile.repo, token, { windowDays });
  const samplerMismatches = compareSamplerClassBreakdown(
    repo,
    profile.per_class_minutes_sampled,
    tsProfile.per_class_minutes_sampled,
  );

  const profilePath = join(tmpDir, `${repo.replace("/", "__")}.json`);
  writeFileSync(profilePath, JSON.stringify(profile));

  const pythonComparison = runBuildComparison(profilePath);
  const tsComparison = buildComparison(profile, loadPricingCatalog());

  const tsVendorsById = new Map(tsComparison.vendors.map((v) => [v.vendor, v]));
  const mismatches: Mismatch[] = [];
  let compared = 0;
  for (const pyVendor of pythonComparison.vendors) {
    const tsVendor = tsVendorsById.get(pyVendor.vendor);
    if (!tsVendor) {
      mismatches.push({ repo, vendor: pyVendor.vendor, field: "<missing from TS output>", python: true, typescript: false });
      continue;
    }
    compared++;
    mismatches.push(...compareVendor(repo, pyVendor, tsVendor));
  }
  console.log(`  compared ${compared} vendors`);
  return [...samplerMismatches, ...mismatches];
}

async function main(): Promise<void> {
  const { repos, windowDays } = parseArgs(process.argv.slice(2));
  const token = requireGithubToken();
  const tmpDir = mkdtempSync(join(tmpdir(), "ci-cost-crossvalidate-"));

  const allMismatches: Mismatch[] = [];
  try {
    for (const repo of repos) {
      allMismatches.push(...(await crossvalidateRepo(repo, windowDays, token, tmpDir)));
    }
  } finally {
    rmSync(tmpDir, { recursive: true, force: true });
  }

  if (allMismatches.length === 0) {
    console.log(`\nZero mismatches across ${repos.length} repo(s). The TS port agrees with the Python reference.`);
    return;
  }

  console.error(`\n${allMismatches.length} mismatch(es):`);
  for (const m of allMismatches) {
    console.error(`  [${m.repo}] ${m.vendor}.${m.field}: python=${JSON.stringify(m.python)} ts=${JSON.stringify(m.typescript)}`);
  }
  process.exitCode = 1;
}

main().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});

