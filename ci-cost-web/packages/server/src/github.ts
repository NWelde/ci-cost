import { classifyRunnerLabels } from "@ci-cost/pricing";
import type { RunnerClass, RepoVisibility, UsageProfile } from "@ci-cost/pricing";

const API_ROOT = "https://api.github.com";

// GitHub's documented max (100) reliably 502s on some large job listings
// (observed against facebook/react's largest runs, 183 jobs). 50 stayed
// reliable in the same test — ported from pull_github_data.py, which
// disagrees with this project's own plan doc on this number; the Python
// reference wins per this project's stated tie-break rule.
export const PER_PAGE = 50;

export const MIN_RELIABLE_SAMPLE_DAYS = 1.0;
export const MAX_RUNS_FLOOR = 200;
export const MAX_RUNS_CEILING = 2000;
export const MAX_RUNS_SAFETY_MARGIN = 1.2;

// Fetching each run's jobs is one API call per run, and with max runs in the
// hundreds/thousands that's the real bottleneck. 10 is what the Python
// reference settled on as safely under GitHub's undocumented secondary rate
// limits.
export const JOB_FETCH_CONCURRENCY = 10;

export class GitHubApiError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "GitHubApiError";
  }
}

export class InvalidRepoArgumentError extends Error {
  value: string;

  constructor(value: string) {
    super(`Repository must be given as owner/repo, e.g. octocat/hello-world — got ${JSON.stringify(value)}.`);
    this.name = "InvalidRepoArgumentError";
    this.value = value;
  }
}

export interface OwnerAndRepo {
  owner: string;
  repo: string;
}

export function splitOwnerAndRepo(value: string): OwnerAndRepo {
  let stripped = value.trim();
  if (stripped.startsWith("https://github.com/")) {
    stripped = stripped.slice("https://github.com/".length);
  }
  if (stripped.endsWith(".git")) {
    stripped = stripped.slice(0, -".git".length);
  }

  const slashIndex = stripped.indexOf("/");
  if (slashIndex === -1) {
    throw new InvalidRepoArgumentError(value);
  }
  const owner = stripped.slice(0, slashIndex);
  const repo = stripped.slice(slashIndex + 1);
  if (!owner.trim() || !repo.trim() || repo.includes("/")) {
    throw new InvalidRepoArgumentError(value);
  }
  return { owner, repo };
}

interface GitHubJob {
  id?: number;
  status?: string;
  started_at?: string | null;
  completed_at?: string | null;
  runner_id?: number | null;
  labels?: string[];
}

interface GitHubRun {
  id: number;
  created_at: string;
}

async function callGitHubApi(
  token: string,
  path: string,
  params: Record<string, string> = {},
): Promise<unknown> {
  const url = new URL(`${API_ROOT}${path}`);
  for (const [key, value] of Object.entries(params)) {
    url.searchParams.set(key, value);
  }

  const response = await fetch(url, {
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "ci-cost-web",
    },
  });

  if (!response.ok) {
    throw new GitHubApiError(`GitHub API request to ${path} failed: ${response.status} ${response.statusText}`);
  }
  return response.json();
}

async function fetchAllPagesFromGitHubApi<T>(
  token: string,
  path: string,
  listKey: string,
  params: Record<string, string> = {},
  maxItems?: number,
): Promise<T[]> {
  const items: T[] = [];
  let page = 1;
  for (;;) {
    const data = (await callGitHubApi(token, path, { ...params, per_page: String(PER_PAGE), page: String(page) })) as Record<
      string,
      T[]
    >;
    const batch = data[listKey] ?? [];
    items.push(...batch);
    if (maxItems !== undefined && items.length >= maxItems) {
      return items.slice(0, maxItems);
    }
    if (batch.length < PER_PAGE) {
      return items;
    }
    page += 1;
  }
}

async function fetchRepoVisibility(token: string, owner: string, repo: string): Promise<RepoVisibility> {
  const data = (await callGitHubApi(token, `/repos/${owner}/${repo}`)) as { private?: boolean };
  return data.private ? "private" : "public";
}

async function listWorkflowRuns(
  token: string,
  owner: string,
  repo: string,
  since: Date | undefined,
  maxRuns: number,
): Promise<GitHubRun[]> {
  const params: Record<string, string> = {};
  if (since !== undefined) {
    params.created = `>=${since.toISOString().replace(/\.\d+Z$/, "Z")}`;
  }
  return fetchAllPagesFromGitHubApi<GitHubRun>(token, `/repos/${owner}/${repo}/actions/runs`, "workflow_runs", params, maxRuns);
}

async function listJobsForRun(token: string, owner: string, repo: string, runId: number): Promise<GitHubJob[]> {
  return fetchAllPagesFromGitHubApi<GitHubJob>(token, `/repos/${owner}/${repo}/actions/runs/${runId}/jobs`, "jobs");
}

export function computeJobDurationMinutes(job: GitHubJob): number | null {
  if (job.status !== "completed" || !job.started_at || !job.completed_at) {
    return null;
  }
  // GitHub stamps started_at/completed_at even for jobs that never ran on a
  // runner: skipped by an `if:` condition (runner_id null, timestamps
  // sometimes inverted) or cancelled while still queued (runner_id 0, steps
  // empty, but the timestamps can span the whole queue wait, not runtime).
  // Both report a falsy runner_id. Without this check queue time gets
  // counted as usage and an empty label list reaches the classifier.
  if (!job.runner_id) {
    return null;
  }
  const started = new Date(job.started_at).getTime();
  const completed = new Date(job.completed_at).getTime();
  const durationMinutes = (completed - started) / 1000 / 60;
  if (durationMinutes < 0) {
    throw new Error(`job ${job.id ?? "?"} has completed_at before started_at (${job.started_at} -> ${job.completed_at})`);
  }
  return durationMinutes;
}

export interface EstimateMaxRunsResult {
  maxRuns: number;
  runsPerDay: number | null;
}

export async function estimateMaxRuns(
  owner: string,
  repo: string,
  windowDays: number,
  token: string,
): Promise<EstimateMaxRunsResult> {
  const sample = await fetchAllPagesFromGitHubApi<GitHubRun>(
    token,
    `/repos/${owner}/${repo}/actions/runs`,
    "workflow_runs",
    {},
    PER_PAGE,
  );
  if (sample.length < 2) {
    return { maxRuns: MAX_RUNS_FLOOR, runsPerDay: null };
  }

  const timestamps = sample.map((run) => new Date(run.created_at).getTime());
  const spanDays = Math.max((Math.max(...timestamps) - Math.min(...timestamps)) / 86_400_000, MIN_RELIABLE_SAMPLE_DAYS);
  const runsPerDay = sample.length / spanDays;
  const projected = runsPerDay * windowDays * MAX_RUNS_SAFETY_MARGIN;
  const maxRuns = Math.trunc(Math.min(Math.max(projected, MAX_RUNS_FLOOR), MAX_RUNS_CEILING));
  return { maxRuns, runsPerDay };
}

export interface SampleCiUsageOptions {
  windowDays?: number;
  maxRuns?: number | null;
  labelAliases?: Readonly<Record<string, string>>;
}

export async function sampleCiUsageFromGitHub(
  owner: string,
  repo: string,
  token: string,
  options: SampleCiUsageOptions = {},
): Promise<UsageProfile> {
  const windowDays = options.windowDays ?? 30;
  const labelAliases = options.labelAliases ?? {};
  const maxRunsAuto = options.maxRuns === undefined || options.maxRuns === null;

  let maxRuns: number;
  let estimatedRunsPerDay: number | null = null;
  if (maxRunsAuto) {
    const estimate = await estimateMaxRuns(owner, repo, windowDays, token);
    maxRuns = estimate.maxRuns;
    estimatedRunsPerDay = estimate.runsPerDay;
  } else {
    maxRuns = options.maxRuns as number;
  }

  const since = new Date(Date.now() - windowDays * 86_400_000);
  const repoVisibility = await fetchRepoVisibility(token, owner, repo);
  const runs = await listWorkflowRuns(token, owner, repo, since, maxRuns);
  // Hitting the cap means there may be more runs in the window that weren't
  // sampled — the monthly extrapolation below is still computed from
  // whatever was fetched, so this is surfaced rather than silently
  // under-counting a busier-than-estimated repo.
  const windowPossiblyTruncated = runs.length >= maxRuns;

  const perClassMinutesSampled: Record<RunnerClass, number> = {};
  let jobCount = 0;
  let earliestRunAt: number | null = null;

  for (const run of runs) {
    const createdAt = new Date(run.created_at).getTime();
    if (earliestRunAt === null || createdAt < earliestRunAt) {
      earliestRunAt = createdAt;
    }
  }

  const pendingRuns = [...runs];
  const workers = Array.from({ length: JOB_FETCH_CONCURRENCY }, async () => {
    for (;;) {
      const run = pendingRuns.shift();
      if (run === undefined) {
        return;
      }
      const jobs = await listJobsForRun(token, owner, repo, run.id);
      for (const job of jobs) {
        const duration = computeJobDurationMinutes(job);
        if (duration === null) {
          continue;
        }
        const runnerClass = classifyRunnerLabels(job.labels ?? [], labelAliases);
        perClassMinutesSampled[runnerClass] = (perClassMinutesSampled[runnerClass] ?? 0) + duration;
        jobCount += 1;
      }
    }
  });
  await Promise.all(workers);

  const now = Date.now();
  const rawSampledDays = earliestRunAt !== null ? (now - earliestRunAt) / 86_400_000 : windowDays;
  const sampledDays = Math.min(windowDays, Math.max(rawSampledDays, MIN_RELIABLE_SAMPLE_DAYS));
  const lowConfidence = rawSampledDays < MIN_RELIABLE_SAMPLE_DAYS;

  const perClassMinutesMonthly: Record<RunnerClass, number> = {};
  for (const [runnerClass, minutes] of Object.entries(perClassMinutesSampled)) {
    perClassMinutesMonthly[runnerClass] = (minutes / sampledDays) * 30;
  }

  const measuredMinutes = Object.values(perClassMinutesSampled).reduce((sum, minutes) => sum + minutes, 0);

  return {
    owner,
    repo,
    window_days: windowDays,
    sampled_days: sampledDays,
    measured_minutes: measuredMinutes,
    extrapolation_factor: 30 / sampledDays,
    sampled_run_count: runs.length,
    sampled_job_count: jobCount,
    max_runs_used: maxRuns,
    max_runs_auto: maxRunsAuto,
    repo_visibility: repoVisibility,
    window_possibly_truncated: windowPossiblyTruncated,
    estimated_runs_per_day: estimatedRunsPerDay,
    low_confidence: lowConfidence,
    per_class_minutes_sampled: perClassMinutesSampled,
    per_class_minutes_monthly: perClassMinutesMonthly,
  };
}
