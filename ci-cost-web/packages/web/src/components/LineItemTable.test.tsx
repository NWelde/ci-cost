// Tests for <LineItemTable> — the expanded per-runner-class breakdown under
// a VendorRow. See plan/05-web-client.md ("LineItemTable"): runner class,
// monthly minutes, rate/min, monthly cost; credit columns only for
// credit-priced vendors; excluded rows below in --excluded with "not
// available" instead of a cost; baseCostNote under the table.
//
// LineItemTable.tsx does not exist yet
// (packages/web/src/components/LineItemTable.tsx). This file fixes its
// public contract so the eventual implementation has an unambiguous target.
// Running this file today must fail with a "Cannot find module
// './LineItemTable'" style error, not a bug in the test itself.
//
// ------------------------------------------------------------------------
// Chosen public contract (implementation MUST match this exactly):
// ------------------------------------------------------------------------
// Named export `LineItemTable` from "./LineItemTable", props:
//   {
//     lineItems: LineItem[];
//     excludedLineItems: ExcludedLineItem[];
//     baseCostNote?: string | null;
//   }
//
// Renders a `<table>` (role="table") with a header row containing at least
// "runner class" / "monthly minutes" / "rate" (or "rate/min" /
// "rate per minute") / "cost" style column headers (case-insensitive,
// substring match), and one data row per lineItem showing:
//   - runnerClass
//   - monthlyMinutes
//   - ratePerMinute
//   - monthlyCost
//
// Credit columns:
//   - When NOT ONE lineItem has a non-null creditsPerMinute/monthlyCredits,
//     no column header or cell mentions "credit" anywhere in the table.
//   - When AT LEAST ONE lineItem has a non-null creditsPerMinute (and
//     monthlyCredits), the table gains credit columns, and every row -
//     including per-minute-only rows if mixed - renders under them
//     (credits cell may be blank/dash for a row with null credits, but the
//     column itself must exist).
//
// Excluded line items:
//   - Each excludedLineItem renders as its own row (within the same table
//     or a distinct one - this suite only requires it to be inside the
//     table role element for this component) showing its runnerClass and
//     monthlyMinutes, and the literal text "not available" in place of a
//     cost figure.
//   - No excludedLineItems -> no "not available" text anywhere.
//
// baseCostNote:
//   - When provided (non-null, non-empty string), it renders as visible
//     text somewhere under the table.
//   - When null/undefined, that text is absent.

import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { LineItemTable } from "./LineItemTable.js";
import { makeExcludedLineItem, makeLineItem } from "../test/fixtures.js";

describe("LineItemTable — per-minute vendor, no credit columns", () => {
  it("renders runner class, monthly minutes, rate, and cost for each line item", () => {
    const lineItems = [
      makeLineItem({
        runnerClass: "ubuntu-latest",
        monthlyMinutes: 8167.4,
        ratePerMinute: 0.008,
        monthlyCost: 65.34,
      }),
    ];
    render(<LineItemTable lineItems={lineItems} excludedLineItems={[]} />);

    const table = screen.getByRole("table");
    expect(within(table).getByText(/ubuntu-latest/)).toBeInTheDocument();
    expect(within(table).getByText(/8,167 min/)).toBeInTheDocument();
    expect(within(table).getByText(/\$0\.0080/)).toBeInTheDocument();
    expect(within(table).getByText(/\$65\.34/)).toBeInTheDocument();
  });

  it("renders no credit-related column or cell when no line item has credits", () => {
    const lineItems = [makeLineItem({ creditsPerMinute: null, monthlyCredits: null })];
    render(<LineItemTable lineItems={lineItems} excludedLineItems={[]} />);

    const table = screen.getByRole("table");
    expect(within(table).queryByText(/credit/i)).not.toBeInTheDocument();
  });
});

describe("LineItemTable — credit-based vendor gains credit columns", () => {
  it("renders creditsPerMinute and monthlyCredits when at least one line item has them", () => {
    const lineItems = [
      makeLineItem({
        runnerClass: "ubuntu-latest",
        creditsPerMinute: 1.5,
        monthlyCredits: 12251.1,
      }),
    ];
    render(<LineItemTable lineItems={lineItems} excludedLineItems={[]} />);

    const table = screen.getByRole("table");
    expect(within(table).getAllByText(/credit/i).length).toBeGreaterThanOrEqual(2);
    expect(within(table).getByText(/1\.5/)).toBeInTheDocument();
    expect(within(table).getByText(/12,251\.1/)).toBeInTheDocument();
  });
});

describe("LineItemTable — excluded line items", () => {
  it("renders no 'not available' text when there are no excluded line items", () => {
    render(<LineItemTable lineItems={[makeLineItem()]} excludedLineItems={[]} />);

    expect(screen.queryByText(/not available/i)).not.toBeInTheDocument();
  });

  it("renders each excluded line item's runner class and minutes with 'not available' instead of a cost", () => {
    const excludedLineItems = [
      makeExcludedLineItem({ runnerClass: "macos-latest-xlarge", monthlyMinutes: 240 }),
    ];
    render(<LineItemTable lineItems={[makeLineItem()]} excludedLineItems={excludedLineItems} />);

    const table = screen.getByRole("table");
    expect(within(table).getByText(/macos-latest-xlarge/)).toBeInTheDocument();
    expect(within(table).getByText(/240/)).toBeInTheDocument();
    expect(within(table).getByText(/not available/i)).toBeInTheDocument();
  });
});

describe("LineItemTable — baseCostNote", () => {
  it("renders the note text when provided", () => {
    render(
      <LineItemTable
        lineItems={[makeLineItem()]}
        excludedLineItems={[]}
        baseCostNote="Warpbuild charges a per-seat platform fee this catalog cannot state."
      />,
    );

    expect(
      screen.getByText(/Warpbuild charges a per-seat platform fee this catalog cannot state\./),
    ).toBeInTheDocument();
  });

  it("renders no note text when baseCostNote is null", () => {
    render(<LineItemTable lineItems={[makeLineItem()]} excludedLineItems={[]} baseCostNote={null} />);

    expect(screen.queryByText(/per-seat platform fee/)).not.toBeInTheDocument();
  });
});
