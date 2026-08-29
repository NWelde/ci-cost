import type { UsageProfile } from "@ci-cost/pricing";

// STAND-IN for plan/02-github-sampler.md, which has not been built yet.
// Signature matches that plan's sampleCiUsageFromGitHub exactly, so nothing
// in resolvers.ts should need to change once the real implementation lands
// here — only this file's body gets replaced.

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

// Placeholder profile: zero measured minutes, honest about being empty
// rather than inventing plausible-looking usage. Task 02 replaces this with
// a real GitHub REST API sample.
export async function sampleCiUsageFromGitHub(
  owner: string,
  repo: string,
  _token: string,
  options: SampleOptions = {},
): Promise<UsageProfile> {
  const windowDays = options.windowDays ?? 30;
  return {
    owner,
    repo,
    repo_visibility: "public",
    window_days: windowDays,
    sampled_days: windowDays,
    measured_minutes: 0,
    extrapolation_factor: 1,
    sampled_run_count: 0,
    sampled_job_count: 0,
    max_runs_used: options.maxRuns ?? 200,
    max_runs_auto: options.maxRuns == null,
    window_possibly_truncated: false,
    estimated_runs_per_day: null,
    low_confidence: true,
    per_class_minutes_sampled: {},
    per_class_minutes_monthly: {},
  };
}
