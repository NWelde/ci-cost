import { afterEach, describe, expect, it, vi } from "vitest";
import { UnrecognizedRunnerLabelError } from "@ci-cost/pricing";
import {
  GitHubApiError,
  InvalidRepoArgumentError,
  MAX_RUNS_CEILING,
  MAX_RUNS_FLOOR,
  computeJobDurationMinutes,
  estimateMaxRuns,
  sampleCiUsageFromGitHub,
  splitOwnerAndRepo,
} from "../src/github.js";
import { fakeJob, fakeRun, installFakeGitHubFetch } from "./fixtures.js";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("splitOwnerAndRepo", () => {
  it("accepts a plain owner/repo", () => {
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

  it("throws InvalidRepoArgumentError with the offending value when there is no slash", () => {
    expect(() => splitOwnerAndRepo("octocat")).toThrow(InvalidRepoArgumentError);
    try {
      splitOwnerAndRepo("octocat");
      expect.unreachable();
    } catch (e) {
      expect(String((e as Error).message)).toContain("octocat");
    }
  });

  it("throws for an empty owner", () => {
    expect(() => splitOwnerAndRepo("/hello-world")).toThrow(InvalidRepoArgumentError);
  });

  it("throws for an empty repo", () => {
    expect(() => splitOwnerAndRepo("octocat/")).toThrow(InvalidRepoArgumentError);
  });

  it("throws when repo contains an extra slash", () => {
    expect(() => splitOwnerAndRepo("octocat/hello/world")).toThrow(InvalidRepoArgumentError);
  });
});

describe("computeJobDurationMinutes", () => {
  it("returns the elapsed minutes for a normal completed job", () => {
    const job = fakeJob({ started_at: "2026-08-01T00:00:00Z", completed_at: "2026-08-01T00:05:00Z" });
    expect(computeJobDurationMinutes(job)).toBe(5);
  });

  it("returns null when status is not completed", () => {
    expect(computeJobDurationMinutes(fakeJob({ status: "queued" }))).toBeNull();
  });

  it("returns null when started_at is missing", () => {
    expect(computeJobDurationMinutes(fakeJob({ started_at: null }))).toBeNull();
  });

  it("returns null when completed_at is missing", () => {
    expect(computeJobDurationMinutes(fakeJob({ completed_at: null }))).toBeNull();
  });

  it("returns null when runner_id is null (skipped by an if: condition)", () => {
    expect(computeJobDurationMinutes(fakeJob({ runner_id: null }))).toBeNull();
  });

  it("returns null when runner_id is 0 (cancelled while queued)", () => {
    expect(computeJobDurationMinutes(fakeJob({ runner_id: 0 }))).toBeNull();
  });

  it("throws when completed_at precedes started_at", () => {
    const job = fakeJob({ started_at: "2026-08-01T00:05:00Z", completed_at: "2026-08-01T00:00:00Z" });
    expect(() => computeJobDurationMinutes(job)).toThrow();
  });
});

describe("estimateMaxRuns", () => {
  it("returns the floor with a null runs/day when fewer than two runs exist", async () => {
    installFakeGitHubFetch({ estimateRunsPage: [] });
    const result = await estimateMaxRuns("octocat", "hello-world", 30, "test-token");
    expect(result).toEqual({ maxRuns: MAX_RUNS_FLOOR, runsPerDay: null });
  });

  it("returns the floor with a null runs/day for exactly one run", async () => {
    installFakeGitHubFetch({ estimateRunsPage: [fakeRun()] });
    const result = await estimateMaxRuns("octocat", "hello-world", 30, "test-token");
    expect(result).toEqual({ maxRuns: MAX_RUNS_FLOOR, runsPerDay: null });
  });

  it("projects runs/day across the window with the safety margin", async () => {
    // 20 runs within under a day (span clamped up to MIN_RELIABLE_SAMPLE_DAYS)
    // -> 20 runs/day. windowDays=30, safety margin 1.2 -> 20*30*1.2 = 720,
    // inside [floor, ceiling] so the projection itself is what's asserted.
    const runs = Array.from({ length: 20 }, (_, i) =>
      fakeRun({ id: i, created_at: new Date(Date.parse("2026-08-01T00:00:00Z") + i * 1000).toISOString() }),
    );
    installFakeGitHubFetch({ estimateRunsPage: runs });
    const result = await estimateMaxRuns("octocat", "hello-world", 30, "test-token");
    expect(result.runsPerDay).toBe(20);
    expect(result.maxRuns).toBe(720); // 20 * 30 * 1.2
  });

  it("clamps the projection to MAX_RUNS_CEILING for a very active repo", async () => {
    // The estimate sample itself is capped at PER_PAGE (50) runs, so with
    // that many runs within under a day (clamped to MIN_RELIABLE_SAMPLE_DAYS)
    // runsPerDay tops out at 50. A wide enough window still pushes the
    // projection (50 * windowDays * 1.2) past the ceiling.
    const runs = Array.from({ length: 60 }, (_, i) =>
      fakeRun({ id: i, created_at: new Date(Date.parse("2026-08-01T00:00:00Z") + i * 100).toISOString() }),
    );
    installFakeGitHubFetch({ estimateRunsPage: runs });
    const result = await estimateMaxRuns("octocat", "hello-world", 40, "test-token");
    expect(result.maxRuns).toBe(MAX_RUNS_CEILING);
  });

  it("clamps the projection to MAX_RUNS_FLOOR for a very quiet repo", async () => {
    const runs = [fakeRun({ created_at: "2026-08-01T00:00:00Z" }), fakeRun({ created_at: "2026-08-31T00:00:00Z" })];
    installFakeGitHubFetch({ estimateRunsPage: runs });
    const result = await estimateMaxRuns("octocat", "hello-world", 30, "test-token");
    expect(result.maxRuns).toBe(MAX_RUNS_FLOOR);
  });
});

describe("sampleCiUsageFromGitHub", () => {
  it("sends the required headers on every request", async () => {
    const { calls } = installFakeGitHubFetch({
      repo: { private: true },
      windowedRunsPages: [[fakeRun({ id: 1 })]],
      jobsByRunId: { 1: [fakeJob()] },
    });

    await sampleCiUsageFromGitHub("octocat", "hello-world", "test-token", { maxRuns: 5 });

    expect(calls.length).toBeGreaterThan(0);
    for (const call of calls) {
      expect(call.headers.Authorization).toBe("Bearer test-token");
      expect(call.headers.Accept).toBe("application/vnd.github+json");
      expect(call.headers["X-GitHub-Api-Version"]).toBe("2022-11-28");
      expect(call.headers["User-Agent"]).toBeTruthy();
    }
  });

  it("computes per_class_minutes_monthly from sampled minutes scaled by 30/sampled_days", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-08-15T00:00:00Z"));

    installFakeGitHubFetch({
      repo: { private: true },
      windowedRunsPages: [[fakeRun({ id: 1, created_at: "2026-08-05T00:00:00Z" })]],
      jobsByRunId: {
        1: [
          fakeJob({
            runner_id: 1,
            labels: ["ubuntu-latest"],
            started_at: "2026-08-05T00:00:00Z",
            completed_at: "2026-08-05T01:00:00Z", // 60 minutes
          }),
        ],
      },
    });

    const profile = await sampleCiUsageFromGitHub("octocat", "hello-world", "test-token", {
      windowDays: 30,
      maxRuns: 5,
    });

    expect(profile.sampled_days).toBe(10);
    expect(profile.extrapolation_factor).toBe(3);
    expect(profile.per_class_minutes_sampled["linux-x64-default"]).toBe(60);
    expect(profile.per_class_minutes_monthly["linux-x64-default"]).toBe(180);
    expect(profile.low_confidence).toBe(false);
  });

  it("marks window_possibly_truncated true only when the fetched runs hit the max_runs cap", async () => {
    installFakeGitHubFetch({
      windowedRunsPages: [[fakeRun({ id: 1 }), fakeRun({ id: 2 })]],
      jobsByRunId: { 1: [fakeJob()], 2: [fakeJob()] },
    });
    const truncated = await sampleCiUsageFromGitHub("octocat", "hello-world", "test-token", { maxRuns: 1 });
    expect(truncated.window_possibly_truncated).toBe(true);
    expect(truncated.sampled_run_count).toBe(1);
  });

  it("marks window_possibly_truncated false when fewer runs than the cap were found", async () => {
    installFakeGitHubFetch({
      windowedRunsPages: [[fakeRun({ id: 1 })]],
      jobsByRunId: { 1: [fakeJob()] },
    });
    const notTruncated = await sampleCiUsageFromGitHub("octocat", "hello-world", "test-token", { maxRuns: 5 });
    expect(notTruncated.window_possibly_truncated).toBe(false);
  });

  it("returns empty minute maps rather than throwing when there are zero runs in the window", async () => {
    installFakeGitHubFetch({ windowedRunsPages: [[]] });
    const profile = await sampleCiUsageFromGitHub("octocat", "hello-world", "test-token", { maxRuns: 5 });
    expect(profile.per_class_minutes_sampled).toEqual({});
    expect(profile.per_class_minutes_monthly).toEqual({});
    expect(profile.sampled_run_count).toBe(0);
    expect(profile.sampled_job_count).toBe(0);
  });

  it("skips a job with a null duration before it ever reaches the classifier", async () => {
    installFakeGitHubFetch({
      windowedRunsPages: [[fakeRun({ id: 1 })]],
      jobsByRunId: {
        // runner_id null (skipped job) with a label the classifier would
        // otherwise reject — proves it's never classified, not just that
        // classification happens not to fail.
        1: [fakeJob({ runner_id: null, labels: ["totally-bogus-unknown-label"] })],
      },
    });
    const profile = await sampleCiUsageFromGitHub("octocat", "hello-world", "test-token", { maxRuns: 5 });
    expect(profile.per_class_minutes_sampled).toEqual({});
    expect(profile.sampled_job_count).toBe(0);
  });

  it("lets an unrecognized runner label's classifier error propagate rather than swallowing it", async () => {
    installFakeGitHubFetch({
      windowedRunsPages: [[fakeRun({ id: 1 })]],
      jobsByRunId: {
        1: [fakeJob({ runner_id: 1, labels: ["totally-bogus-unknown-label"] })],
      },
    });
    await expect(
      sampleCiUsageFromGitHub("octocat", "hello-world", "test-token", { maxRuns: 5 }),
    ).rejects.toBeInstanceOf(UnrecognizedRunnerLabelError);
  });

  it("sets max_runs_auto and uses estimateMaxRuns's result when maxRuns is not given", async () => {
    installFakeGitHubFetch({
      estimateRunsPage: [],
      windowedRunsPages: [[]],
    });
    const profile = await sampleCiUsageFromGitHub("octocat", "hello-world", "test-token", {});
    expect(profile.max_runs_auto).toBe(true);
    expect(profile.max_runs_used).toBe(MAX_RUNS_FLOOR);
    expect(profile.estimated_runs_per_day).toBeNull();
  });

  it("sets max_runs_auto false and skips estimation when maxRuns is given explicitly", async () => {
    installFakeGitHubFetch({ windowedRunsPages: [[]] });
    const profile = await sampleCiUsageFromGitHub("octocat", "hello-world", "test-token", { maxRuns: 50 });
    expect(profile.max_runs_auto).toBe(false);
    expect(profile.max_runs_used).toBe(50);
    expect(profile.estimated_runs_per_day).toBeNull();
  });

  it("reports repo_visibility from the repo endpoint", async () => {
    installFakeGitHubFetch({ repo: { private: false }, windowedRunsPages: [[]] });
    const publicProfile = await sampleCiUsageFromGitHub("octocat", "hello-world", "test-token", { maxRuns: 5 });
    expect(publicProfile.repo_visibility).toBe("public");
  });

  it("reports repo_visibility private for a private repo", async () => {
    installFakeGitHubFetch({ repo: { private: true }, windowedRunsPages: [[]] });
    const privateProfile = await sampleCiUsageFromGitHub("octocat", "hello-world", "test-token", { maxRuns: 5 });
    expect(privateProfile.repo_visibility).toBe("private");
  });

  it("surfaces a non-2xx GitHub response as a GitHubApiError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("nope", { status: 403, statusText: "Forbidden" })),
    );
    await expect(
      sampleCiUsageFromGitHub("octocat", "hello-world", "test-token", { maxRuns: 5 }),
    ).rejects.toBeInstanceOf(GitHubApiError);
  });
});
