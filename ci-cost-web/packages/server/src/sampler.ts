import { classifyRunnerLabels, type UsageProfile } from "@ci-cost/pricing";

// Port of skills/ci-cost/scripts/pull_github_data.py. Constants below are
// carried over from that file's CURRENT values, not plan/02-github-sampler.md's
// (that plan doc's PER_PAGE=100 / JOB_FETCH_CONCURRENCY=8 are stale — the
// Python reference moved to 50/10 after 100 reliably 502'd on large job
// listings, reproduced against facebook/react's largest runs).
const API_ROOT = "https://api.github.com";
const PER_PAGE = 50;
const JOB_FETCH_CONCURRENCY = 10;
const MIN_RELIABLE_SAMPLE_DAYS = 1.0;
const MAX_RUNS_FLOOR = 200;
const MAX_RUNS_CEILING = 2000;
const MAX_RUNS_SAFETY_MARGIN = 1.2;

export class GitHubApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "GitHubApiError";
    this.status = status;
  }
}

export class InvalidRepoArgumentError extends Error {
  constructor(value: string) {
    super(`"${value}" is not a valid repository. Enter it as owner/repo.`);
    this.name = "InvalidRepoArgumentError";
  }
}

export function splitOwnerAndRepo(input: string): { owner: string; repo: string } {
  const stripped = input
    .trim()
    .replace(/^https:\/\/github\.com\//, "")
    .replace(/\.git$/, "");
  const parts = stripped.split("/").filter(Boolean);
  if (parts.length !== 2) {
    throw new InvalidRepoArgumentError(input);
  }
  const [owner, repo] = parts as [string, string];
  return { owner, repo };
}

export interface SampleOptions {
  windowDays?: number;
  maxRuns?: number | null;
  labelAliases?: Record<string, string>;
}

// Jobs stamp started_at/completed_at even for jobs that never ran on a
// runner: skipped by an `if:` condition (runner_id null, timestamps
// sometimes inverted) or cancelled while still queued (runner_id 0, steps
// empty, but timestamps can span the whole queue wait — not runtime). Both
// report a falsy runner_id. Without this check queue time gets counted as
// usage and an empty label list reaches the classifier.
export function computeJobDurationMinutes(job: Record<string, unknown>): number | null {
  if (job.status !== "completed" || !job.started_at || !job.completed_at) {
    return null;
  }
  if (!job.runner_id) {
    return null;
  }
  const started = new Date(job.started_at as string).getTime();
  const completed = new Date(job.completed_at as string).getTime();
  const duration = (completed - started) / 60000;
  if (duration < 0) {
    throw new Error(
      `job ${String(job.id ?? "?")} has completed_at before started_at (${job.started_at as string} -> ${job.completed_at as string})`,
    );
  }
  return duration;
}

async function callGithubApi(pathAndQuery: string, token: string): Promise<any> {
  const response = await fetch(`${API_ROOT}${pathAndQuery}`, {
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "ci-cost-web",
    },
  });
  if (!response.ok) {
    throw new GitHubApiError(response.status, `GitHub API request to ${pathAndQuery} failed: ${response.status}`);
  }
  return response.json();
}

async function fetchAllPagesFromGithubApi<T>(
  path: string,
  listKey: string,
  params: Record<string, string>,
  maxItems: number | undefined,
  token: string,
): Promise<T[]> {
  const items: T[] = [];
  let page = 1;
  while (true) {
    const searchParams = new URLSearchParams({ ...params, per_page: String(PER_PAGE), page: String(page) });
    const data = await callGithubApi(`${path}?${searchParams.toString()}`, token);
    const batch: T[] = data[listKey] ?? [];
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

function listWorkflowRuns(
  owner: string,
  repo: string,
  sinceIso: string | undefined,
  maxRuns: number,
  token: string,
): Promise<Record<string, unknown>[]> {
  const params: Record<string, string> = {};
  if (sinceIso !== undefined) {
    params.created = `>=${sinceIso}`;
  }
  return fetchAllPagesFromGithubApi(`/repos/${owner}/${repo}/actions/runs`, "workflow_runs", params, maxRuns, token);
}

function listJobsForRun(owner: string, repo: string, runId: number, token: string): Promise<Record<string, unknown>[]> {
  return fetchAllPagesFromGithubApi(`/repos/${owner}/${repo}/actions/runs/${runId}/jobs`, "jobs", {}, undefined, token);
}

// Sizes the run cap to this repo's own recent activity instead of one fixed
// number for every repo. Fetches a single page of the most recent runs (no
// `since` filter, so it reflects current activity regardless of the
// requested window) and projects a runs/day rate across windowDays with a
// safety margin, clamped to [MAX_RUNS_FLOOR, MAX_RUNS_CEILING].
async function estimateMaxRuns(
  owner: string,
  repo: string,
  windowDays: number,
  token: string,
): Promise<{ maxRuns: number; runsPerDay: number | null }> {
  const sample = await fetchAllPagesFromGithubApi<Record<string, unknown>>(
    `/repos/${owner}/${repo}/actions/runs`,
    "workflow_runs",
    {},
    PER_PAGE,
    token,
  );
  if (sample.length < 2) {
    return { maxRuns: MAX_RUNS_FLOOR, runsPerDay: null };
  }
  const timestamps = sample.map((run) => new Date(run.created_at as string).getTime());
  const spanDays = Math.max((Math.max(...timestamps) - Math.min(...timestamps)) / 86400000, MIN_RELIABLE_SAMPLE_DAYS);
  const runsPerDay = sample.length / spanDays;
  const projected = runsPerDay * windowDays * MAX_RUNS_SAFETY_MARGIN;
  const maxRuns = Math.floor(Math.min(Math.max(projected, MAX_RUNS_FLOOR), MAX_RUNS_CEILING));
  return { maxRuns, runsPerDay };
}

// Bounded worker pool, not Promise.all over the whole run list — that opens
// one socket per run. Once any task throws, no new work is scheduled, but
// tasks already in flight in other workers are left to finish rather than
// force-cancelled (matches the Python reference: futures not yet started are
// cancelled, futures already running have no hard-cancel and run to
// completion).
async function mapWithConcurrency<T, R>(items: T[], limit: number, fn: (item: T) => Promise<R>): Promise<R[]> {
  const results: R[] = new Array(items.length);
  let nextIndex = 0;
  let stopped = false;
  let firstError: unknown;

  async function worker(): Promise<void> {
    while (!stopped) {
      const current = nextIndex++;
      if (current >= items.length) return;
      try {
        results[current] = await fn(items[current] as T);
      } catch (err) {
        stopped = true;
        if (firstError === undefined) firstError = err;
      }
    }
  }

  const workerCount = Math.max(1, Math.min(limit, items.length));
  await Promise.all(Array.from({ length: workerCount }, () => worker()));
  if (firstError !== undefined) throw firstError;
  return results;
}

export async function sampleCiUsageFromGitHub(
  owner: string,
  repo: string,
  token: string,
  options: SampleOptions = {},
): Promise<UsageProfile> {
  const windowDays = options.windowDays ?? 30;
  const labelAliases = options.labelAliases ?? {};
  const maxRunsAuto = options.maxRuns == null;
  let maxRuns = options.maxRuns ?? MAX_RUNS_FLOOR;
  let estimatedRunsPerDay: number | null = null;

  if (maxRunsAuto) {
    const estimate = await estimateMaxRuns(owner, repo, windowDays, token);
    maxRuns = estimate.maxRuns;
    estimatedRunsPerDay = estimate.runsPerDay;
  }

  const sinceIso = new Date(Date.now() - windowDays * 86400000).toISOString();
  const visibilityBody = await callGithubApi(`/repos/${owner}/${repo}`, token);
  const repoVisibility: string = visibilityBody.private ? "private" : "public";

  const runs = await listWorkflowRuns(owner, repo, sinceIso, maxRuns, token);
  // Hitting the cap means there may be more runs in the window that weren't
  // sampled — the monthly extrapolation below is still computed from
  // whatever was fetched, so this is surfaced rather than silently
  // under-counting a busier-than-estimated repo.
  const windowPossiblyTruncated = runs.length >= maxRuns;

  let earliestRunAt: number | null = null;
  for (const run of runs) {
    const createdAt = new Date(run.created_at as string).getTime();
    if (earliestRunAt === null || createdAt < earliestRunAt) {
      earliestRunAt = createdAt;
    }
  }

  const jobsPerRun = await mapWithConcurrency(runs, JOB_FETCH_CONCURRENCY, (run) =>
    listJobsForRun(owner, repo, run.id as number, token),
  );

  const perClassMinutes: Record<string, number> = {};
  let jobCount = 0;
  for (const jobs of jobsPerRun) {
    for (const job of jobs) {
      const duration = computeJobDurationMinutes(job);
      if (duration === null) continue;
      const runnerClass = classifyRunnerLabels((job.labels as string[]) ?? [], labelAliases);
      perClassMinutes[runnerClass] = (perClassMinutes[runnerClass] ?? 0) + duration;
      jobCount += 1;
    }
  }

  const now = Date.now();
  const rawSampledDays = earliestRunAt !== null ? (now - earliestRunAt) / 86400000 : windowDays;
  const sampledDays = Math.min(windowDays, Math.max(rawSampledDays, MIN_RELIABLE_SAMPLE_DAYS));
  const lowConfidence = rawSampledDays < MIN_RELIABLE_SAMPLE_DAYS;

  const perClassMinutesMonthly: Record<string, number> = {};
  for (const [runnerClass, minutes] of Object.entries(perClassMinutes)) {
    perClassMinutesMonthly[runnerClass] = (minutes / sampledDays) * 30;
  }
  const measuredMinutes = Object.values(perClassMinutes).reduce((sum, v) => sum + v, 0);

  return {
    owner,
    repo,
    window_days: windowDays,
    sampled_days: sampledDays,
    measured_minutes: measuredMinutes,
    extrapolation_factor: sampledDays ? 30 / sampledDays : null,
    sampled_run_count: runs.length,
    sampled_job_count: jobCount,
    max_runs_used: maxRuns,
    max_runs_auto: maxRunsAuto,
    repo_visibility: repoVisibility,
    window_possibly_truncated: windowPossiblyTruncated,
    estimated_runs_per_day: estimatedRunsPerDay,
    low_confidence: lowConfidence,
    per_class_minutes_sampled: perClassMinutes,
    per_class_minutes_monthly: perClassMinutesMonthly,
  };
}
