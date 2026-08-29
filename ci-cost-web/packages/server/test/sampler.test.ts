// Tests for packages/server/src/sampler.ts — the real GitHub REST API
// sampler that replaces the zero-minute stub currently in that file (see
// its header comment: "Task 02 replaces this with a real GitHub REST API
// sample"). This module does not exist yet in its real form; these tests
// fix its behavior against the Python reference implementation,
// skills/ci-cost/scripts/pull_github_data.py, which is ground truth.
//
// Constants ported from the Python file (NOT plan/02-github-sampler.md,
// whose PER_PAGE=100 / JOB_FETCH_CONCURRENCY=8 are stale):
//   PER_PAGE = 50
//   JOB_FETCH_CONCURRENCY = 10
//   MIN_RELIABLE_SAMPLE_DAYS = 1.0
//   MAX_RUNS_FLOOR = 200, MAX_RUNS_CEILING = 2000, MAX_RUNS_SAFETY_MARGIN = 1.2
//
// Running this file today must fail because sampler.ts's current stub does
// not export computeJobDurationMinutes and its sampleCiUsageFromGitHub
// never calls fetch — not because of a typo in this test file.

import { afterEach, describe, expect, it, vi } from "vitest";
import { UnrecognizedRunnerLabelError } from "@ci-cost/pricing";
import {
  GitHubApiError,
  InvalidRepoArgumentError,
  computeJobDurationMinutes,
  sampleCiUsageFromGitHub,
  splitOwnerAndRepo,
} from "../src/sampler.js";

// ---------------------------------------------------------------------
// splitOwnerAndRepo
// ---------------------------------------------------------------------

describe("splitOwnerAndRepo", () => {
  it("accepts owner/repo", () => {
    expect(splitOwnerAndRepo("octocat/hello-world")).toEqual({
      owner: "octocat",
      repo: "hello-world",
    });
  });

  it("strips a leading https://github.com/", () => {
    expect(splitOwnerAndRepo("https://github.com/octocat/hello-world")).toEqual({
      owner: "octocat",
      repo: "hello-world",
    });
  });

  it("strips a trailing .git", () => {
    expect(splitOwnerAndRepo("octocat/hello-world.git")).toEqual({
      owner: "octocat",
      repo: "hello-world",
    });
  });

  it("strips both a leading URL and a trailing .git together", () => {
    expect(splitOwnerAndRepo("https://github.com/octocat/hello-world.git")).toEqual({
      owner: "octocat",
      repo: "hello-world",
    });
  });

  it.each([
    ["", "empty string"],
    ["no-slash-here", "no slash"],
    ["owner/repo/extra", "extra slash"],
    ["/repo", "empty owner"],
    ["owner/", "empty repo"],
    ["   /repo", "whitespace-only owner"],
  ])("throws InvalidRepoArgumentError on %s (%s)", (value) => {
    expect(() => splitOwnerAndRepo(value)).toThrow(InvalidRepoArgumentError);
  });
});

// ---------------------------------------------------------------------
// computeJobDurationMinutes
// ---------------------------------------------------------------------

function completedJob(overrides: Record<string, unknown> = {}) {
  return {
    status: "completed",
    started_at: "2026-01-01T00:00:00Z",
    completed_at: "2026-01-01T00:10:00Z",
    runner_id: 123,
    labels: ["ubuntu-latest"],
    ...overrides,
  };
}

describe("computeJobDurationMinutes", () => {
  it("returns the correct minute duration for a valid completed job", () => {
    expect(computeJobDurationMinutes(completedJob())).toBe(10);
  });

  it("returns null when status is not completed", () => {
    expect(computeJobDurationMinutes(completedJob({ status: "in_progress" }))).toBeNull();
    expect(computeJobDurationMinutes(completedJob({ status: "queued" }))).toBeNull();
  });

  it("returns null when started_at is missing", () => {
    expect(computeJobDurationMinutes(completedJob({ started_at: null }))).toBeNull();
  });

  it("returns null when completed_at is missing", () => {
    expect(computeJobDurationMinutes(completedJob({ completed_at: null }))).toBeNull();
  });

  it("returns null when runner_id is falsy (0), even with valid completed status and timestamps", () => {
    expect(computeJobDurationMinutes(completedJob({ runner_id: 0 }))).toBeNull();
  });

  it("returns null when runner_id is null, even with valid completed status and timestamps", () => {
    expect(computeJobDurationMinutes(completedJob({ runner_id: null }))).toBeNull();
  });

  it("returns null when runner_id is undefined (absent from the payload)", () => {
    const job = completedJob();
    delete (job as Record<string, unknown>).runner_id;
    expect(computeJobDurationMinutes(job)).toBeNull();
  });

  it("throws when completed_at precedes started_at", () => {
    expect(() =>
      computeJobDurationMinutes(
        completedJob({ started_at: "2026-01-01T00:10:00Z", completed_at: "2026-01-01T00:00:00Z" }),
      ),
    ).toThrow();
  });
});

// ---------------------------------------------------------------------
// sampleCiUsageFromGitHub
// ---------------------------------------------------------------------

function jsonResponse(body: unknown, init: { ok?: boolean; status?: number } = {}) {
  const ok = init.ok ?? true;
  const status = init.status ?? (ok ? 200 : 500);
  return {
    ok,
    status,
    json: () => Promise.resolve(body),
  } as Response;
}

function run(overrides: Record<string, unknown> = {}) {
  return {
    id: 1,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function job(overrides: Record<string, unknown> = {}) {
  return {
    status: "completed",
    started_at: "2026-01-01T00:00:00Z",
    completed_at: "2026-01-01T00:10:00Z",
    runner_id: 1,
    labels: ["ubuntu-latest"],
    ...overrides,
  };
}

function parseUrl(url: string) {
  return new URL(url, "https://api.github.com");
}

/**
 * Routes a fetch mock across the three endpoints the sampler uses:
 *   GET /repos/{owner}/{repo}                       -> visibility
 *   GET /repos/{owner}/{repo}/actions/runs           -> run list (paginated)
 *   GET /repos/{owner}/{repo}/actions/runs/{id}/jobs -> jobs for one run
 *
 * `runsPages` and `estimateRunsPages` are keyed by page number (1-based).
 * The runs-list endpoint is distinguished from the max-runs-estimate probe
 * by the presence of a `created` query param (the estimate probe omits it).
 */
function makeGitHubFetchMock(opts: {
  visibility?: { private: boolean };
  runsPages?: unknown[][];
  estimateRunsPages?: unknown[][];
  jobsByRunId?: Record<number, unknown[]>;
  status?: { path: RegExp; status: number }[];
}) {
  const visibility = opts.visibility ?? { private: false };
  const runsPages = opts.runsPages ?? [[]];
  const estimateRunsPages = opts.estimateRunsPages ?? runsPages;
  const jobsByRunId = opts.jobsByRunId ?? {};

  return vi.fn(async (input: string | URL, init?: RequestInit) => {
    const url = parseUrl(typeof input === "string" ? input : input.toString());

    for (const s of opts.status ?? []) {
      if (s.path.test(url.pathname)) {
        return jsonResponse({ message: "error" }, { ok: false, status: s.status });
      }
    }

    if (/\/actions\/runs\/\d+\/jobs$/.test(url.pathname)) {
      const runId = Number(url.pathname.match(/\/actions\/runs\/(\d+)\/jobs$/)?.[1]);
      return jsonResponse({ jobs: jobsByRunId[runId] ?? [] });
    }

    if (/\/actions\/runs$/.test(url.pathname)) {
      const page = Number(url.searchParams.get("page") ?? "1");
      const isEstimateProbe = !url.searchParams.has("created");
      const pages = isEstimateProbe ? estimateRunsPages : runsPages;
      const batch = pages[page - 1] ?? [];
      return jsonResponse({ workflow_runs: batch });
    }

    if (/^\/repos\/[^/]+\/[^/]+$/.test(url.pathname)) {
      return jsonResponse(visibility);
    }

    throw new Error(`Unhandled fetch in test: ${url.toString()}`);
  });
}

describe("sampleCiUsageFromGitHub", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("sends Authorization, Accept, and X-GitHub-Api-Version headers on every request", async () => {
    const fetchMock = makeGitHubFetchMock({ runsPages: [[]] });
    vi.stubGlobal("fetch", fetchMock);

    await sampleCiUsageFromGitHub("acme", "widgets", "my-token", { maxRuns: 10 });

    expect(fetchMock).toHaveBeenCalled();
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const headers = new Headers(init.headers);
    expect(headers.get("authorization")).toBe("Bearer my-token");
    expect(headers.get("accept")).toBe("application/vnd.github+json");
    expect(headers.get("x-github-api-version")).toBe("2022-11-28");
  });

  it("flows a public repo's visibility through to repo_visibility", async () => {
    vi.stubGlobal(
      "fetch",
      makeGitHubFetchMock({ visibility: { private: false }, runsPages: [[]] }),
    );
    const profile = await sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 10 });
    expect(profile.repo_visibility).toBe("public");
  });

  it("flows a private repo's visibility through to repo_visibility", async () => {
    vi.stubGlobal(
      "fetch",
      makeGitHubFetchMock({ visibility: { private: true }, runsPages: [[]] }),
    );
    const profile = await sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 10 });
    expect(profile.repo_visibility).toBe("private");
  });

  it("returns an empty-but-valid profile (not a throw) for zero runs in the window", async () => {
    vi.stubGlobal("fetch", makeGitHubFetchMock({ runsPages: [[]] }));
    const profile = await sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 10 });
    expect(profile.sampled_run_count).toBe(0);
    expect(profile.sampled_job_count).toBe(0);
    expect(profile.per_class_minutes_sampled).toEqual({});
    expect(profile.per_class_minutes_monthly).toEqual({});
  });

  it("walks multiple pages when a page comes back full (PER_PAGE = 50)", async () => {
    const page1 = Array.from({ length: 50 }, (_, i) =>
      run({ id: i + 1, created_at: "2026-01-01T00:00:00Z" }),
    );
    const page2 = Array.from({ length: 10 }, (_, i) =>
      run({ id: 51 + i, created_at: "2026-01-01T00:00:00Z" }),
    );
    const jobsByRunId: Record<number, unknown[]> = {};
    for (const r of [...page1, ...page2]) {
      jobsByRunId[(r as { id: number }).id] = [];
    }
    const fetchMock = makeGitHubFetchMock({
      runsPages: [page1, page2],
      jobsByRunId,
    });
    vi.stubGlobal("fetch", fetchMock);

    const profile = await sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 60 });
    expect(profile.sampled_run_count).toBe(60);

    const runsCalls = fetchMock.mock.calls.filter(([u]) =>
      /\/actions\/runs\?/.test(typeof u === "string" ? u : u.toString()) ||
      /\/actions\/runs$/.test((typeof u === "string" ? u : u.toString()).split("?")[0] ?? ""),
    );
    // At least two distinct pages of the runs-list endpoint were fetched.
    const pageNumbers = new Set(
      runsCalls
        .map(([u]) => parseUrl(typeof u === "string" ? u : u.toString()).searchParams.get("page"))
        .filter((p) => p !== null),
    );
    expect(pageNumbers.has("1")).toBe(true);
    expect(pageNumbers.has("2")).toBe(true);
  });

  it("fetches jobs for every run and aggregates minutes across multiple runs", async () => {
    const runs = [
      run({ id: 1, created_at: "2026-01-01T00:00:00Z" }),
      run({ id: 2, created_at: "2026-01-02T00:00:00Z" }),
      run({ id: 3, created_at: "2026-01-03T00:00:00Z" }),
    ];
    const jobsByRunId = {
      1: [job({ started_at: "2026-01-01T00:00:00Z", completed_at: "2026-01-01T00:05:00Z" })],
      2: [job({ started_at: "2026-01-02T00:00:00Z", completed_at: "2026-01-02T00:07:00Z" })],
      3: [job({ started_at: "2026-01-03T00:00:00Z", completed_at: "2026-01-03T00:03:00Z" })],
    };
    vi.stubGlobal(
      "fetch",
      makeGitHubFetchMock({ runsPages: [runs], jobsByRunId }),
    );

    const profile = await sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 10 });
    expect(profile.sampled_run_count).toBe(3);
    expect(profile.sampled_job_count).toBe(3);
    expect(profile.per_class_minutes_sampled["linux-x64-default"]).toBeCloseTo(15, 5);
  });

  it("classifies minutes per runner class via classifyRunnerLabels and computes monthly = sampled / sampled_days * 30", async () => {
    const now = new Date();
    const fiveDaysAgo = new Date(now.getTime() - 5 * 86400 * 1000).toISOString();
    const runs = [run({ id: 1, created_at: fiveDaysAgo })];
    const jobsByRunId = {
      1: [
        job({
          labels: ["windows-latest"],
          started_at: fiveDaysAgo,
          completed_at: new Date(new Date(fiveDaysAgo).getTime() + 10 * 60 * 1000).toISOString(),
        }),
      ],
    };
    vi.stubGlobal("fetch", makeGitHubFetchMock({ runsPages: [runs], jobsByRunId }));

    const profile = await sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 10, windowDays: 30 });
    expect(profile.per_class_minutes_sampled["windows-x64"]).toBeCloseTo(10, 5);
    const expectedMonthly = (10 / profile.sampled_days) * 30;
    expect(profile.per_class_minutes_monthly["windows-x64"]).toBeCloseTo(expectedMonthly, 5);
  });

  it("derives sampled_days from the earliest run's created_at, clamped to >= MIN_RELIABLE_SAMPLE_DAYS and <= windowDays", async () => {
    const now = new Date();
    const tenDaysAgo = new Date(now.getTime() - 10 * 86400 * 1000).toISOString();
    const runs = [run({ id: 1, created_at: tenDaysAgo }), run({ id: 2, created_at: now.toISOString() })];
    vi.stubGlobal(
      "fetch",
      makeGitHubFetchMock({
        runsPages: [runs],
        jobsByRunId: { 1: [], 2: [] },
      }),
    );

    const profile = await sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 10, windowDays: 30 });
    expect(profile.sampled_days).toBeGreaterThan(9);
    expect(profile.sampled_days).toBeLessThanOrEqual(30);
    expect(profile.low_confidence).toBe(false);
  });

  it("sets low_confidence true and clamps sampled_days up when the raw span is under 1 day", async () => {
    const now = new Date();
    const oneHourAgo = new Date(now.getTime() - 3600 * 1000).toISOString();
    const runs = [run({ id: 1, created_at: oneHourAgo })];
    vi.stubGlobal(
      "fetch",
      makeGitHubFetchMock({ runsPages: [runs], jobsByRunId: { 1: [] } }),
    );

    const profile = await sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 10, windowDays: 30 });
    expect(profile.low_confidence).toBe(true);
    expect(profile.sampled_days).toBeGreaterThanOrEqual(1.0);
  });

  it("sets window_possibly_truncated true when the fetched run count reaches max_runs", async () => {
    const runs = Array.from({ length: 5 }, (_, i) => run({ id: i + 1 }));
    const jobsByRunId: Record<number, unknown[]> = {};
    for (const r of runs) jobsByRunId[(r as { id: number }).id] = [];
    vi.stubGlobal(
      "fetch",
      makeGitHubFetchMock({ runsPages: [runs], jobsByRunId }),
    );

    const profile = await sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 5 });
    expect(profile.sampled_run_count).toBe(5);
    expect(profile.window_possibly_truncated).toBe(true);
  });

  it("does not set window_possibly_truncated when fewer runs than max_runs were fetched", async () => {
    const runs = [run({ id: 1 })];
    vi.stubGlobal(
      "fetch",
      makeGitHubFetchMock({ runsPages: [runs], jobsByRunId: { 1: [] } }),
    );

    const profile = await sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 200 });
    expect(profile.window_possibly_truncated).toBe(false);
  });

  it("surfaces a 404 GitHub API response as GitHubApiError with .status === 404", async () => {
    vi.stubGlobal(
      "fetch",
      makeGitHubFetchMock({ status: [{ path: /^\/repos\/[^/]+\/[^/]+$/, status: 404 }] }),
    );

    await expect(sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 10 })).rejects.toMatchObject(
      { status: 404 },
    );
    await expect(sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 10 })).rejects.toBeInstanceOf(
      GitHubApiError,
    );
  });

  it("surfaces a 403 GitHub API response as GitHubApiError with .status === 403", async () => {
    vi.stubGlobal(
      "fetch",
      makeGitHubFetchMock({ status: [{ path: /^\/repos\/[^/]+\/[^/]+$/, status: 403 }] }),
    );

    await expect(sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 10 })).rejects.toMatchObject(
      { status: 403 },
    );
  });

  it("surfaces an unrecognized runner label as UnrecognizedRunnerLabelError from @ci-cost/pricing", async () => {
    const runs = [run({ id: 1 })];
    const jobsByRunId = { 1: [job({ labels: ["some-totally-unknown-label"] })] };
    vi.stubGlobal(
      "fetch",
      makeGitHubFetchMock({ runsPages: [runs], jobsByRunId }),
    );

    await expect(
      sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 10 }),
    ).rejects.toBeInstanceOf(UnrecognizedRunnerLabelError);
  });

  it("estimates max_runs from recent activity (no `since` filter) when maxRuns is not given", async () => {
    const now = new Date();
    const estimateRuns = [
      run({ id: 100, created_at: new Date(now.getTime() - 2 * 86400 * 1000).toISOString() }),
      run({ id: 101, created_at: now.toISOString() }),
    ];
    vi.stubGlobal(
      "fetch",
      makeGitHubFetchMock({ estimateRunsPages: [estimateRuns], runsPages: [[]] }),
    );

    const profile = await sampleCiUsageFromGitHub("acme", "widgets", "t", { windowDays: 30 });
    expect(profile.max_runs_auto).toBe(true);
    expect(profile.estimated_runs_per_day).not.toBeNull();
    expect(typeof profile.estimated_runs_per_day).toBe("number");
  });

  it("uses the given maxRuns as-is and sets max_runs_auto false when maxRuns is provided", async () => {
    vi.stubGlobal("fetch", makeGitHubFetchMock({ runsPages: [[]] }));

    const profile = await sampleCiUsageFromGitHub("acme", "widgets", "t", { maxRuns: 42 });
    expect(profile.max_runs_auto).toBe(false);
    expect(profile.max_runs_used).toBe(42);
  });
});
