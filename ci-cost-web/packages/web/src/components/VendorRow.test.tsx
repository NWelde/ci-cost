// Tests for <VendorRow> — one vendor's line in the ledger. See
// plan/05-web-client.md ("VendorRow"): vendor name, total (tabular), a
// ConfidenceBar, a meta line (pricing model + snapshot date), plus
// conditional caveat text, and a toggle for a collapsed LineItemTable.
//
// VendorRow.tsx does not exist yet (packages/web/src/components/VendorRow.tsx).
// This file fixes its public contract so the eventual implementation has an
// unambiguous target. Running this file today must fail with a "Cannot find
// module './VendorRow'" style error, not a bug in the test itself.
//
// ------------------------------------------------------------------------
// Chosen public contract (implementation MUST match this exactly):
// ------------------------------------------------------------------------
// Named export `VendorRow` from "./VendorRow", props:
//   { vendor: VendorEstimate; usageProfile: UsageProfile }
//   (usageProfile is needed only to feed ConfidenceBar's extrapolationFactor/
//   truncated/lowConfidence — VendorRow does not price anything itself)
//
// Rendered elements:
//   - vendor.vendor as visible text (e.g. "github-actions")
//   - vendor.totalMonthlyCost as visible text, in some dollar-formatted form
//     that contains the numeric value (e.g. matches /65\.34/)
//   - a `<ConfidenceBar>` (data-testid="confidence-bar")
//   - a meta line containing both vendor.pricingModel (e.g.
//     "per_minute_by_runner_class") and vendor.snapshotDate (e.g.
//     "2026-07-01") as visible text
//
// Conditional caveat text (each rendered only when its condition holds):
//   - excludedMonthlyMinutes > 0 -> text matching
//     /240 min\/mo it can.t run/ (i.e. "<N> min/mo it can't run"),
//     in an element with class "excluded" (the spec's --excluded semantic
//     class — tested via `.excluded` querySelector or a data-variant
//     attribute containing "excluded"; either satisfies the contract as
//     long as it's a detectable, distinct marker from plain body text)
//   - hasUnmodeledFees -> text "has a fixed fee not priced here", marked
//     with the --verify semantic class the same way
//   - needsVerification -> text "unverified", marked with the --verify
//     semantic class
// None of these three render when their condition is false.
//
// Toggle behavior:
//   - The row itself is (or contains) a `<button>` with accessible name
//     including the vendor name.
//   - A `<LineItemTable>` child is not present in the document (or is
//     visually hidden — this suite treats "not in the document" as the
//     contract, i.e. collapsed content is unmounted, not display:none,
//     matching "not in the document, or hidden" from the top-level spec;
//     since LineItemTable's own contract isn't fixed by this file, the
//     assertion here is on VendorRow's own rendered table markup, detected
//     via `role="table"` / `getByRole("table")`) until the button is
//     clicked once, at which point it appears; clicking again removes it.

import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { fireEvent } from "@testing-library/react";
import { VendorRow } from "./VendorRow.js";
import {
  makeCaveatVendorEstimate,
  makeUsageProfile,
  makeVendorEstimate,
} from "../test/fixtures.js";

describe("VendorRow — always-visible facts", () => {
  it("renders the vendor name, total cost, a confidence bar, and the meta line", () => {
    const vendor = makeVendorEstimate({
      vendor: "github-actions",
      totalMonthlyCost: 65.34,
      pricingModel: "per_minute_by_runner_class",
      snapshotDate: "2026-07-01",
    });
    render(<VendorRow vendor={vendor} usageProfile={makeUsageProfile()} />);

    expect(screen.getByText(/github-actions/)).toBeInTheDocument();
    expect(screen.getByText(/65\.34/)).toBeInTheDocument();
    expect(screen.getByTestId("confidence-bar")).toBeInTheDocument();
    expect(screen.getByText(/per_minute_by_runner_class/)).toBeInTheDocument();
    expect(screen.getByText(/2026-07-01/)).toBeInTheDocument();
  });
});

describe("VendorRow — conditional caveats", () => {
  it("does not render any caveat text for a clean, fully-priced, verified vendor", () => {
    const vendor = makeVendorEstimate({
      excludedMonthlyMinutes: 0,
      hasUnmodeledFees: false,
      needsVerification: false,
    });
    render(<VendorRow vendor={vendor} usageProfile={makeUsageProfile()} />);

    expect(screen.queryByText(/can.t run/)).not.toBeInTheDocument();
    expect(screen.queryByText(/fixed fee not priced here/)).not.toBeInTheDocument();
    expect(screen.queryByText(/unverified/)).not.toBeInTheDocument();
  });

  it("renders all three caveats for a vendor with exclusions, unmodeled fees, and no verification", () => {
    const vendor = makeCaveatVendorEstimate({ excludedMonthlyMinutes: 240 });
    render(<VendorRow vendor={vendor} usageProfile={makeUsageProfile()} />);

    const excludedText = screen.getByText(/240 min\/mo it can.t run/);
    expect(excludedText).toBeInTheDocument();
    expect(
      excludedText.closest('[class*="excluded"], [data-variant*="excluded"]'),
    ).not.toBeNull();

    const feeText = screen.getByText(/has a fixed fee not priced here/);
    expect(feeText).toBeInTheDocument();
    expect(feeText.closest('[class*="verify"], [data-variant*="verify"]')).not.toBeNull();

    const verifyText = screen.getByText(/unverified/);
    expect(verifyText).toBeInTheDocument();
    expect(verifyText.closest('[class*="verify"], [data-variant*="verify"]')).not.toBeNull();
  });

  it("renders only the exclusion caveat when only excludedMonthlyMinutes is set", () => {
    const vendor = makeVendorEstimate({
      excludedMonthlyMinutes: 100,
      hasUnmodeledFees: false,
      needsVerification: false,
    });
    render(<VendorRow vendor={vendor} usageProfile={makeUsageProfile()} />);

    expect(screen.getByText(/100 min\/mo it can.t run/)).toBeInTheDocument();
    expect(screen.queryByText(/fixed fee not priced here/)).not.toBeInTheDocument();
    expect(screen.queryByText(/unverified/)).not.toBeInTheDocument();
  });
});

describe("VendorRow — collapsed line-item table toggles on click", () => {
  it("does not render the line-item table before the row is clicked", () => {
    const vendor = makeVendorEstimate({ vendor: "github-actions" });
    render(<VendorRow vendor={vendor} usageProfile={makeUsageProfile()} />);

    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("renders the line-item table after clicking the row, and hides it again on a second click", () => {
    const vendor = makeVendorEstimate({ vendor: "github-actions" });
    render(<VendorRow vendor={vendor} usageProfile={makeUsageProfile()} />);

    const toggle = screen.getByRole("button", { name: /github-actions/ });

    fireEvent.click(toggle);
    expect(screen.getByRole("table")).toBeInTheDocument();

    fireEvent.click(toggle);
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });
});
