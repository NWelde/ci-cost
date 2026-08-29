// Tests for src/replay.ts, ported line-for-line in behavior from the Python
// reference's replay_cross_vendor_cost.py (UnmappedRunnerClassError,
// UnsupportedPricingModelError, VendorCostResult and its derived properties,
// split_usage_by_vendor_availability, replay_per_minute_by_runner_class,
// replay_credit_based, replay_usage_for_vendor). See that file for the exact
// arithmetic and ordering rules being matched here.
//
// src/replay.ts does not exist yet, so this file currently fails at
// module-resolution time — that is the expected state until it's built.

import { describe, expect, it } from "vitest";
import {
  UnmappedRunnerClassError,
  UnsupportedPricingModelError,
  replayUsageForVendor,
} from "../src/replay.js";
import { catalog, usageProfile, vendorEntry } from "./fixtures.js";
import type { VendorEntry } from "../src/types.js";

describe("replayUsageForVendor: per_minute_by_runner_class", () => {
  it("applies the rate per class; total equals the hand-computed sum", () => {
    const profile = usageProfile({
      per_class_minutes_monthly: {
        "linux-x64-default": 3600,
        "linux-arm64": 1200,
      },
    });
    const entry = vendorEntry({
      rates: { "linux-x64-default": 0.004, "linux-arm64": 0.006 },
      runner_class_equivalents: {
        "linux-x64-default": "linux-x64-default",
        "linux-arm64": "linux-arm64",
      },
    });
    const c = catalog([["example-vendor", entry]]);

    const result = replayUsageForVendor(profile, c, "example-vendor");

    const expectedDefault = 3600 * 0.004;
    const expectedArm = 1200 * 0.006;
    const defaultItem = result.line_items.find((i) => i.runner_class === "linux-x64-default");
    const armItem = result.line_items.find((i) => i.runner_class === "linux-arm64");
    expect(defaultItem?.monthly_cost).toBeCloseTo(expectedDefault);
    expect(armItem?.monthly_cost).toBeCloseTo(expectedArm);
    expect(result.usage_monthly_cost).toBeCloseTo(expectedDefault + expectedArm);
  });

  it("adds a fixed fee on top of usage to produce total_monthly_cost", () => {
    const profile = usageProfile({ per_class_minutes_monthly: { "linux-x64-default": 3600 } });
    const entry = vendorEntry({
      rates: { "linux-x64-default": 0.004 },
      base_monthly_cost: 25,
    });
    const c = catalog([["example-vendor", entry]]);

    const result = replayUsageForVendor(profile, c, "example-vendor");

    const expectedUsage = 3600 * 0.004;
    expect(result.usage_monthly_cost).toBeCloseTo(expectedUsage);
    expect(result.total_monthly_cost).toBeCloseTo(expectedUsage + 25);
  });

  it("a null base_monthly_cost sets has_unmodeled_fees and contributes nothing to the total", () => {
    const profile = usageProfile({ per_class_minutes_monthly: { "linux-x64-default": 3600 } });
    const entry = vendorEntry({
      rates: { "linux-x64-default": 0.004 },
      base_monthly_cost: null,
      base_cost_note: "Annual license, not stateable as one USD figure.",
    });
    const c = catalog([["example-vendor", entry]]);

    const result = replayUsageForVendor(profile, c, "example-vendor");

    const expectedUsage = 3600 * 0.004;
    expect(result.has_unmodeled_fees).toBe(true);
    expect(result.total_monthly_cost).toBeCloseTo(expectedUsage);
  });

  it("excludes a verified-unavailable class, discloses it, and clears is_like_for_like", () => {
    const profile = usageProfile({
      per_class_minutes_monthly: {
        "linux-x64-default": 3600,
        "macos": 600,
      },
    });
    const entry = vendorEntry({
      rates: { "linux-x64-default": 0.004 },
      runner_class_equivalents: {
        "linux-x64-default": "linux-x64-default",
        macos: null,
      },
    });
    const c = catalog([["example-vendor", entry]]);

    const result = replayUsageForVendor(profile, c, "example-vendor");

    expect(result.line_items.some((i) => i.runner_class === "macos")).toBe(false);
    expect(result.excluded_line_items).toEqual([{ runner_class: "macos", monthly_minutes: 600 }]);
    expect(result.excluded_monthly_minutes).toBe(600);
    expect(result.is_like_for_like).toBe(false);
  });

  it("throws UnmappedRunnerClassError rather than silently dropping minutes", () => {
    const profile = usageProfile({
      per_class_minutes_monthly: {
        "linux-x64-default": 3600,
        "windows-x64": 900,
      },
    });
    const entry = vendorEntry({
      rates: { "linux-x64-default": 0.004 },
      // windows-x64 is neither priced nor mapped to null: nobody has
      // checked it, which must throw rather than be excluded.
      runner_class_equivalents: { "linux-x64-default": "linux-x64-default" },
    });
    const c = catalog([["example-vendor", entry]]);

    let thrown: unknown;
    try {
      replayUsageForVendor(profile, c, "example-vendor");
    } catch (err) {
      thrown = err;
    }
    expect(thrown).toBeInstanceOf(UnmappedRunnerClassError);
    // missing_classes' exact container type (Set vs array) isn't pinned by
    // the plan, so normalize before comparing contents.
    expect(Array.from((thrown as UnmappedRunnerClassError).missing_classes)).toEqual(["windows-x64"]);
    expect((thrown as UnmappedRunnerClassError).vendor).toBe("example-vendor");
    expect((thrown as Error).message).toContain("windows-x64");
    expect((thrown as Error).message).toContain("example-vendor");
  });

  it("zeroes standard runner classes on a public repo and marks free_on_public_repo", () => {
    const profile = usageProfile({
      repo_visibility: "public",
      per_class_minutes_monthly: { "linux-x64-default": 3600 },
    });
    const entry = vendorEntry({
      rates: { "linux-x64-default": 0.004 },
      standard_runners_free_for_public_repos: true,
    });
    const c = catalog([["example-vendor", entry]]);

    const result = replayUsageForVendor(profile, c, "example-vendor");

    const item = result.line_items.find((i) => i.runner_class === "linux-x64-default");
    expect(item?.monthly_cost).toBe(0);
    expect(item?.free_on_public_repo).toBe(true);
    expect(result.usage_monthly_cost).toBe(0);
  });

  it("still bills sized runners at full rate on a public repo, never zeroed", () => {
    const profile = usageProfile({
      repo_visibility: "public",
      per_class_minutes_monthly: {
        "linux-x64-default": 3600,
        "linux-x64-8-core": 400,
      },
    });
    const entry = vendorEntry({
      rates: { "linux-x64-default": 0.004, "linux-x64-8-core": 0.016 },
      standard_runners_free_for_public_repos: true,
    });
    const c = catalog([["example-vendor", entry]]);

    const result = replayUsageForVendor(profile, c, "example-vendor");

    const sizedItem = result.line_items.find((i) => i.runner_class === "linux-x64-8-core");
    expect(sizedItem?.monthly_cost).toBeCloseTo(400 * 0.016);
    expect(sizedItem?.free_on_public_repo).toBeUndefined();
  });

  it("a vendor without a declared free tier is unaffected by public repo visibility", () => {
    const profile = usageProfile({
      repo_visibility: "public",
      per_class_minutes_monthly: { "linux-x64-default": 3600 },
    });
    const entry = vendorEntry({
      rates: { "linux-x64-default": 0.004 },
      standard_runners_free_for_public_repos: undefined,
    });
    const c = catalog([["example-vendor", entry]]);

    const result = replayUsageForVendor(profile, c, "example-vendor");

    const item = result.line_items.find((i) => i.runner_class === "linux-x64-default");
    expect(item?.monthly_cost).toBeCloseTo(3600 * 0.004);
    expect(item?.free_on_public_repo).toBeUndefined();
  });

  it("splits availability against the rate table before applying visibility zeroing (order matters)", () => {
    // linux-x64-default is priced (so available) and, separately, would be
    // zeroed for free on a public repo. It is deliberately absent from
    // runner_class_equivalents (nobody has explicitly mapped it) — if
    // availability were checked against a mapping that treats "absent" as
    // unavailable, or if visibility zeroing were applied before the
    // availability split, this class would wrongly end up excluded instead
    // of priced at $0.
    const profile = usageProfile({
      repo_visibility: "public",
      per_class_minutes_monthly: { "linux-x64-default": 3600 },
    });
    const entry = vendorEntry({
      rates: { "linux-x64-default": 0.004 },
      runner_class_equivalents: undefined,
      standard_runners_free_for_public_repos: true,
    });
    const c = catalog([["example-vendor", entry]]);

    const result = replayUsageForVendor(profile, c, "example-vendor");

    expect(result.excluded_line_items).toEqual([]);
    expect(result.is_like_for_like).toBe(true);
    const item = result.line_items.find((i) => i.runner_class === "linux-x64-default");
    expect(item).toBeDefined();
    expect(item?.monthly_cost).toBe(0);
    expect(item?.free_on_public_repo).toBe(true);
  });
});

describe("replayUsageForVendor: credit_based", () => {
  it("keeps monthly_credits on the line item and converts to monthly_cost via usd_per_credit", () => {
    const profile = usageProfile({ per_class_minutes_monthly: { "linux-x64-default": 3600 } });
    const entry = vendorEntry({
      pricing_model: "credit_based",
      rates: undefined,
      credits_per_minute: { "linux-x64-default": 2 },
      usd_per_credit: 0.01,
    });
    const c = catalog([["example-vendor", entry]]);

    const result = replayUsageForVendor(profile, c, "example-vendor");

    const item = result.line_items.find((i) => i.runner_class === "linux-x64-default");
    const expectedCredits = 3600 * 2;
    expect(item?.monthly_credits).toBe(expectedCredits);
    expect(item?.credits_per_minute).toBe(2);
    expect(item?.monthly_cost).toBeCloseTo(expectedCredits * 0.01);
    expect(result.usage_monthly_cost).toBeCloseTo(expectedCredits * 0.01);
  });
});

describe("replayUsageForVendor: unsupported pricing model", () => {
  it("throws UnsupportedPricingModelError for a pricing_model the replay layer cannot model", () => {
    const profile = usageProfile({ per_class_minutes_monthly: { "linux-x64-default": 3600 } });
    // Bypass validateCatalog (which rejects this model) — this test is
    // specifically about replay.ts's own guard against an entry that
    // somehow got in with an unsupported model.
    const entry = {
      pricing_model: "per_active_user_flat_plus_usage",
      plan_tier: "Per-seat",
      source_url: "https://example.invalid/pricing",
      snapshot_date: "2026-08-01",
      base_monthly_cost: 0,
    } as unknown as VendorEntry;
    const c = catalog([["example-vendor", entry]]);

    let thrown: unknown;
    try {
      replayUsageForVendor(profile, c, "example-vendor");
    } catch (err) {
      thrown = err;
    }
    expect(thrown).toBeInstanceOf(UnsupportedPricingModelError);
    expect((thrown as UnsupportedPricingModelError).pricing_model).toBe("per_active_user_flat_plus_usage");
    expect((thrown as UnsupportedPricingModelError).vendor).toBe("example-vendor");
  });
});
