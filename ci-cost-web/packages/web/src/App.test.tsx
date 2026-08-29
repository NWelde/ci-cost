// Integration tests for <App> — the top-level component wiring RepoInput,
// the fetchEstimate call, and every result/error/idle state together. See
// plan/05-web-client.md's "States and copy" table and "Buttons keep their
// verb through the flow" note.
//
// App.tsx does not exist yet (packages/web/src/App.tsx). This file fixes its
// public behavior so the eventual implementation has an unambiguous target.
// Running this file today must fail with a "Cannot find module './App'" (or
// "./api.js has no export" style) error, not a bug in the test itself.
//
// ------------------------------------------------------------------------
// Chosen public contract (implementation MUST match this exactly):
// ------------------------------------------------------------------------
// Default (or named) export `App` from "./App", no props — it owns its own
// state and calls `fetchEstimate` from "./api.js" directly.
//
// State -> copy, verbatim substrings (see plan/05-web-client.md's table):
//   Idle:
//     "Reads the last 30 days of Actions runs and prices the measured
//     minutes against every vendor in the catalog."
//   Sampling (fetchEstimate called, promise not yet settled):
//     "Sampling run history…" and NO progress bar / percentage anywhere
//     (no role="progressbar", no text matching /\d+\s*%/).
//   No runs (fetchEstimate rejects with code NO_RUNS):
//     "No Actions runs in the last 30 days. Try a longer window, or a repo
//     that runs CI." (App's own copy for this state - NOT the raw server
//     message, which per the error-code table is the different string "No
//     Actions runs in the last N days. Nothing to price.")
//   Error, any other code (e.g. GITHUB_NOT_FOUND):
//     the thrown error's `.message` text, plus a "Try again" button;
//     clicking "Try again" calls fetchEstimate again with the same
//     repo/windowDays as the last submission.
//   Success, lowConfidence=true (usageProfile.sampledDays=1.3,
//   extrapolationFactor=23):
//     "Sampled 1.3 days of history. Monthly figures are that sample
//     multiplied by 23." rendered above the vendor results.
//   Footer, always present once an estimate has loaded:
//     the `disclaimer` string from the Estimate, and text containing
//     "catalog v" followed by `catalogVersion` (e.g. "catalog v2026.07.1").
//
// Submission wiring:
//   - Entering "owner/repo" in RepoInput and submitting calls
//     `fetchEstimate("owner/repo", 30)` (30 = RepoInput's default window).
//   - On success, the result heading reads "Estimate for owner/repo" -
//     never "Submit for owner/repo" or similar (RepoInput's button verb,
//     "Estimate", carries through to the result heading).

import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import {
  makeEstimate,
  makeUsageProfile,
  sampleLowConfidenceEstimate,
} from "./test/fixtures.js";

const { fetchEstimate } = vi.hoisted(() => ({ fetchEstimate: vi.fn() }));

vi.mock("./api.js", () => ({
  fetchEstimate,
  EstimateError: class EstimateError extends Error {
    code: string;
    constructor(code: string, message: string) {
      super(message);
      this.code = code;
    }
  },
}));

async function submitRepo(repo: string) {
  const input = screen.getByPlaceholderText("owner/repo");
  fireEvent.change(input, { target: { value: repo } });
  fireEvent.click(screen.getByRole("button", { name: "Estimate" }));
}

describe("App — idle state", () => {
  afterEach(() => {
    vi.resetAllMocks();
  });

  it("shows the idle copy before any submission", async () => {
    const { App } = await import("./App.js");
    render(<App />);

    expect(
      screen.getByText(
        "Reads the last 30 days of Actions runs and prices the measured minutes against every vendor in the catalog.",
      ),
    ).toBeInTheDocument();
  });
});

describe("App — sampling state", () => {
  afterEach(() => {
    vi.resetAllMocks();
  });

  it('shows "Sampling run history…" with no progress bar while the fetch is in flight', async () => {
    fetchEstimate.mockReturnValue(new Promise(() => {})); // never resolves
    const { App } = await import("./App.js");
    render(<App />);

    await submitRepo("nwelde/ci-cost");

    expect(await screen.findByText("Sampling run history…")).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
    expect(screen.queryByText(/\d+\s*%/)).not.toBeInTheDocument();
  });
});

describe("App — no runs state", () => {
  afterEach(() => {
    vi.resetAllMocks();
  });

  it("shows the no-runs copy when fetchEstimate rejects with NO_RUNS", async () => {
    const { EstimateError } = await import("./api.js");
    fetchEstimate.mockRejectedValue(
      new (EstimateError as unknown as new (c: string, m: string) => Error)(
        "NO_RUNS",
        "No Actions runs in the last 30 days. Nothing to price.",
      ),
    );
    const { App } = await import("./App.js");
    render(<App />);

    await submitRepo("nwelde/quiet-repo");

    expect(
      await screen.findByText(
        "No Actions runs in the last 30 days. Try a longer window, or a repo that runs CI.",
      ),
    ).toBeInTheDocument();
  });
});

describe("App — generic error state", () => {
  afterEach(() => {
    vi.resetAllMocks();
  });

  it("shows the error message and a working Try again button for GITHUB_NOT_FOUND", async () => {
    const { EstimateError } = await import("./api.js");
    const ErrorCtor = EstimateError as unknown as new (c: string, m: string) => Error;
    fetchEstimate.mockRejectedValueOnce(
      new ErrorCtor(
        "GITHUB_NOT_FOUND",
        "No repository by that name, or this deployment's token can't see it.",
      ),
    );
    const { App } = await import("./App.js");
    render(<App />);

    await submitRepo("nwelde/does-not-exist");

    expect(
      await screen.findByText(
        "No repository by that name, or this deployment's token can't see it.",
      ),
    ).toBeInTheDocument();
    const retryButton = screen.getByRole("button", { name: "Try again" });

    fetchEstimate.mockResolvedValueOnce(makeEstimate());
    fireEvent.click(retryButton);

    await waitFor(() => expect(fetchEstimate).toHaveBeenCalledTimes(2));
    expect(fetchEstimate).toHaveBeenNthCalledWith(2, "nwelde/does-not-exist", 30);
  });
});

describe("App — success, lowConfidence", () => {
  afterEach(() => {
    vi.resetAllMocks();
  });

  it("shows the low-confidence sentence above the results", async () => {
    fetchEstimate.mockResolvedValue(sampleLowConfidenceEstimate);
    const { App } = await import("./App.js");
    render(<App />);

    await submitRepo("nwelde/ci-cost");

    expect(
      await screen.findByText(
        "Sampled 1.3 days of history. Monthly figures are that sample multiplied by 23.",
      ),
    ).toBeInTheDocument();
  });
});

describe("App — footer", () => {
  afterEach(() => {
    vi.resetAllMocks();
  });

  it("always shows the disclaimer and catalog version once an estimate has loaded", async () => {
    const estimate = makeEstimate({
      catalogVersion: "2026.07.1",
      disclaimer: "Rates are a versioned snapshot, not a live quote. Verify current pricing before acting.",
    });
    fetchEstimate.mockResolvedValue(estimate);
    const { App } = await import("./App.js");
    render(<App />);

    await submitRepo("nwelde/ci-cost");

    expect(
      await screen.findByText(
        "Rates are a versioned snapshot, not a live quote. Verify current pricing before acting.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/catalog v2026\.07\.1/)).toBeInTheDocument();
  });
});

describe("App — submission wiring and result heading", () => {
  afterEach(() => {
    vi.resetAllMocks();
  });

  it("calls fetchEstimate with the entered repo/window and heads the result 'Estimate for owner/repo'", async () => {
    const estimate = makeEstimate({
      usageProfile: makeUsageProfile({ owner: "owner", repo: "repo" }),
    });
    fetchEstimate.mockResolvedValue(estimate);
    const { App } = await import("./App.js");
    render(<App />);

    await submitRepo("owner/repo");

    expect(fetchEstimate).toHaveBeenCalledWith("owner/repo", 30);
    expect(await screen.findByText("Estimate for owner/repo")).toBeInTheDocument();
    expect(screen.queryByText(/Submit for owner\/repo/)).not.toBeInTheDocument();
  });
});
