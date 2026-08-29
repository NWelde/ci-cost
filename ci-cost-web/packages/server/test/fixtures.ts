import { vi } from "vitest";

export interface FakeJob {
  status?: string;
  started_at?: string | null;
  completed_at?: string | null;
  runner_id?: number | null;
  labels?: string[];
  id?: number;
}

export function fakeJob(overrides: Partial<FakeJob> = {}): FakeJob {
  return {
    status: "completed",
    started_at: "2026-08-01T00:00:00Z",
    completed_at: "2026-08-01T00:05:00Z",
    runner_id: 1,
    labels: ["ubuntu-latest"],
    id: 1,
    ...overrides,
  };
}

export interface FakeRun {
  id: number;
  created_at: string;
}

export function fakeRun(overrides: Partial<FakeRun> = {}): FakeRun {
  return {
    id: 1,
    created_at: "2026-08-01T00:00:00Z",
    ...overrides,
  };
}

// A minimal stand-in for the three GitHub REST endpoints github.ts calls.
// Keyed by exact pathname; matched against the URL fetch is called with.
export interface FakeGitHubApi {
  repo?: { private: boolean };
  // estimateMaxRuns always makes exactly one call (no `since` param, capped
  // at PER_PAGE items) — a single page is enough to serve every call to it.
  estimateRunsPage?: FakeRun[];
  // The windowed run listing (`since` present) pages until a short page.
  // Each entry here is one page, consumed by page number in order.
  windowedRunsPages?: FakeRun[][];
  // jobsByRunId[runId] is the full job list returned for that run (single page).
  jobsByRunId?: Record<number, FakeJob[]>;
}

export function installFakeGitHubFetch(api: FakeGitHubApi): {
  calls: { url: string; headers: Record<string, string> }[];
} {
  const calls: { url: string; headers: Record<string, string> }[] = [];

  const fetchMock = vi.fn(async (input: string | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const headers: Record<string, string> = {};
    if (init?.headers) {
      for (const [k, v] of Object.entries(init.headers as Record<string, string>)) {
        headers[k] = v;
      }
    }
    calls.push({ url, headers });

    const parsed = new URL(url);

    if (/\/actions\/runs\/\d+\/jobs$/.test(parsed.pathname)) {
      const match = /\/actions\/runs\/(\d+)\/jobs$/.exec(parsed.pathname);
      const runId = Number(match?.[1]);
      const jobs = api.jobsByRunId?.[runId] ?? [];
      return jsonResponse({ jobs });
    }

    if (/\/actions\/runs$/.test(parsed.pathname)) {
      const page = Number(parsed.searchParams.get("page") ?? "1");
      if (!parsed.searchParams.has("created")) {
        // estimateMaxRuns's unfiltered lookback: always page 1.
        return jsonResponse({ workflow_runs: api.estimateRunsPage ?? [] });
      }
      const pages = api.windowedRunsPages ?? [[]];
      const runs = pages[page - 1] ?? [];
      return jsonResponse({ workflow_runs: runs });
    }

    if (/^\/repos\/[^/]+\/[^/]+$/.test(parsed.pathname)) {
      return jsonResponse(api.repo ?? { private: true });
    }

    throw new Error(`installFakeGitHubFetch: unhandled URL ${url}`);
  });

  vi.stubGlobal("fetch", fetchMock);
  return { calls };
}

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
}
