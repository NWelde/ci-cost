// Tests for <MeasuredSummary> — the measured-usage block that sits above the
// vendor ledger. See plan/05-web-client.md ("MeasuredSummary"): renders
// measuredMinutes, sampledDays, sampledRunCount, sampledJobCount, visibility,
// and the extrapolation factor as literal text "×9.7 to reach a month",
// with a <ConfidenceBar> below it.
//
// MeasuredSummary.tsx does not exist yet
// (packages/web/src/components/MeasuredSummary.tsx). This file fixes its
// public contract so the eventual implementation has an unambiguous target.
// Running this file today must fail with a "Cannot find module
// './MeasuredSummary'" style error, not a bug in the test itself.
//
// ------------------------------------------------------------------------
// Chosen public contract (implementation MUST match this exactly):
// ------------------------------------------------------------------------
// Named export `MeasuredSummary` from "./MeasuredSummary", props:
//   { usageProfile: UsageProfile }   (the UsageProfile shape from
//   packages/web/src/test/fixtures.ts, mirroring the GraphQL type 1:1)
//
// Renders, as visible text somewhere in the component:
//   - `measuredMinutes` (e.g. "842")
//   - `sampledDays` (e.g. "12.4")
//   - `sampledRunCount` (e.g. "58")
//   - `sampledJobCount` (e.g. "121")
//   - `repoVisibility` (e.g. "public")
//   - the extrapolation factor as the literal string "×9.7 to reach a
//     month" when extrapolationFactor is 9.7 (one decimal place, no
//     rounding beyond what the number itself carries for this fixture)
//
// Renders a `<ConfidenceBar>` (data-testid="confidence-bar", per
// ConfidenceBar.tsx's contract) below the numbers, with props:
//   - extrapolationFactor === usageProfile.extrapolationFactor
//   - truncated === usageProfile.windowPossiblyTruncated
//   - lowConfidence === usageProfile.lowConfidence
// (Verified here via ConfidenceBar's own rendered DOM — e.g. the solid-fill
// width encodes extrapolationFactor, data-truncated encodes truncated, and
// the bar's height/data-low-confidence attribute encodes lowConfidence — so
// this test does not need to mock ConfidenceBar.)

import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MeasuredSummary } from "./MeasuredSummary.js";
import { makeUsageProfile } from "../test/fixtures.js";

describe("MeasuredSummary — renders the measured facts as text", () => {
  it("shows measuredMinutes, sampledDays, sampledRunCount, sampledJobCount, and visibility", () => {
    const usageProfile = makeUsageProfile({
      measuredMinutes: 842,
      sampledDays: 12.4,
      sampledRunCount: 58,
      sampledJobCount: 121,
      repoVisibility: "public",
    });
    render(<MeasuredSummary usageProfile={usageProfile} />);

    expect(screen.getByText(/842/)).toBeInTheDocument();
    expect(screen.getAllByText(/12\.4/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/58/)).toBeInTheDocument();
    expect(screen.getByText(/121/)).toBeInTheDocument();
    expect(screen.getByText(/public/)).toBeInTheDocument();
  });

  it('renders the extrapolation factor as the literal text "×9.7 to reach a month"', () => {
    const usageProfile = makeUsageProfile({ extrapolationFactor: 9.7 });
    render(<MeasuredSummary usageProfile={usageProfile} />);

    expect(screen.getByText("×9.7 to reach a month")).toBeInTheDocument();
  });

  it("shows private visibility text for a private repo", () => {
    const usageProfile = makeUsageProfile({ repoVisibility: "private" });
    render(<MeasuredSummary usageProfile={usageProfile} />);

    expect(screen.getByText(/private/)).toBeInTheDocument();
  });
});

describe("MeasuredSummary — renders a ConfidenceBar wired to the usage profile", () => {
  it("passes extrapolationFactor through to the confidence bar's solid-fill width", () => {
    const usageProfile = makeUsageProfile({ extrapolationFactor: 9.7 });
    render(<MeasuredSummary usageProfile={usageProfile} />);

    const solid = screen.getByTestId("confidence-bar-solid");
    const width = Number((solid.style.width || "").replace("%", ""));
    expect(width).toBeCloseTo(100 / 9.7, 1);
  });

  it("passes windowPossiblyTruncated through as the tick / data-truncated marker", () => {
    const usageProfile = makeUsageProfile({ windowPossiblyTruncated: true });
    render(<MeasuredSummary usageProfile={usageProfile} />);

    expect(screen.getByTestId("confidence-bar")).toHaveAttribute("data-truncated", "true");
    expect(screen.getByTestId("confidence-bar-tick")).toBeInTheDocument();
  });

  it("does not render a tick when windowPossiblyTruncated is false", () => {
    const usageProfile = makeUsageProfile({ windowPossiblyTruncated: false });
    render(<MeasuredSummary usageProfile={usageProfile} />);

    expect(screen.getByTestId("confidence-bar")).toHaveAttribute("data-truncated", "false");
    expect(screen.queryByTestId("confidence-bar-tick")).not.toBeInTheDocument();
  });

  it("passes lowConfidence through to the bar's low-confidence marker", () => {
    const usageProfile = makeUsageProfile({ lowConfidence: true });
    render(<MeasuredSummary usageProfile={usageProfile} />);

    expect(screen.getByTestId("confidence-bar")).toHaveAttribute("data-low-confidence", "true");
  });
});
