// Tests for <RepoInput> — the repo/window/estimate form.
// See plan/05-web-client.md ("RepoInput"): a text input (placeholder
// owner/repo) plus a window selector (7/30/90 days, 30 default) plus an
// Estimate button. Enter submits. Disabled while a request is in flight.
//
// RepoInput.tsx does not exist yet (packages/web/src/components/RepoInput.tsx).
// This file fixes its public contract so the eventual implementation has an
// unambiguous target. Running this file today must fail with a "Cannot find
// module './RepoInput'" style error, not a bug in the test itself.
//
// ------------------------------------------------------------------------
// Chosen public contract (implementation MUST match this exactly):
// ------------------------------------------------------------------------
// Named export `RepoInput` from "./RepoInput", props:
//   {
//     loading: boolean;
//     onSubmit: (repo: string, windowDays: number) => void;
//   }
//
// Rendered elements, queried by accessible role/label (no invented testids
// needed — these are ordinary form controls):
//   - a text `<input>` with placeholder text "owner/repo"
//   - a `<select>` (or equivalent) offering options 7 / 30 / 90, defaulting to 30
//   - a `<button>` with accessible name "Estimate"
//
// Behavior:
//   - Typing a repo string into the input and pressing Enter (without
//     clicking anything) calls `onSubmit(repoValue, currentWindowDays)`.
//   - Clicking the "Estimate" button calls `onSubmit(repoValue,
//     currentWindowDays)` with the same arguments Enter would have produced.
//   - Changing the window selector before submitting changes the second
//     argument passed to `onSubmit`.
//   - When `loading` is true, the "Estimate" button is disabled (the input
//     is also expected to be disabled, per the spec's "disabled while a
//     request is in flight" — asserted here too).
//   - When `loading` is false, both are enabled.

import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { RepoInput } from "./RepoInput.js";

function getInput() {
  return screen.getByPlaceholderText("owner/repo");
}

function getWindowSelect() {
  return screen.getByRole("combobox");
}

function getEstimateButton() {
  return screen.getByRole("button", { name: "Estimate" });
}

describe("RepoInput — default rendering", () => {
  it("renders the repo input, a window selector defaulted to 30, and an Estimate button", () => {
    render(<RepoInput loading={false} onSubmit={vi.fn()} />);

    expect(getInput()).toBeInTheDocument();
    expect(getWindowSelect()).toHaveValue("30");
    expect(getEstimateButton()).toBeInTheDocument();
  });

  it("offers 7, 30, and 90 as window options", () => {
    render(<RepoInput loading={false} onSubmit={vi.fn()} />);

    const options = screen.getAllByRole("option").map((o) => (o as HTMLOptionElement).value);
    expect(options.sort()).toEqual(["30", "7", "90"].sort());
  });
});

describe("RepoInput — submission", () => {
  it("Enter in the input calls onSubmit with the typed repo and the default window (30)", () => {
    const onSubmit = vi.fn();
    render(<RepoInput loading={false} onSubmit={onSubmit} />);

    fireEvent.change(getInput(), { target: { value: "nwelde/ci-cost" } });
    fireEvent.keyDown(getInput(), { key: "Enter", code: "Enter" });

    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledWith("nwelde/ci-cost", 30);
  });

  it("clicking Estimate calls onSubmit with the typed repo and window", () => {
    const onSubmit = vi.fn();
    render(<RepoInput loading={false} onSubmit={onSubmit} />);

    fireEvent.change(getInput(), { target: { value: "nwelde/ci-cost" } });
    fireEvent.click(getEstimateButton());

    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledWith("nwelde/ci-cost", 30);
  });

  it("changing the window selector changes the windowDays argument passed to onSubmit", () => {
    const onSubmit = vi.fn();
    render(<RepoInput loading={false} onSubmit={onSubmit} />);

    fireEvent.change(getInput(), { target: { value: "nwelde/ci-cost" } });
    fireEvent.change(getWindowSelect(), { target: { value: "90" } });
    fireEvent.click(getEstimateButton());

    expect(onSubmit).toHaveBeenCalledWith("nwelde/ci-cost", 90);
  });
});

describe("RepoInput — loading disables the form", () => {
  it("disables the Estimate button and the input while loading", () => {
    render(<RepoInput loading={true} onSubmit={vi.fn()} />);

    expect(getEstimateButton()).toBeDisabled();
    expect(getInput()).toBeDisabled();
  });

  it("enables the Estimate button and the input when not loading", () => {
    render(<RepoInput loading={false} onSubmit={vi.fn()} />);

    expect(getEstimateButton()).toBeEnabled();
    expect(getInput()).toBeEnabled();
  });
});
