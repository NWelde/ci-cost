// Proves that src/types.ts has the exact field set the plan (plan/01-pricing-core.md,
// "UsageProfile fields" and the base_monthly_cost / runner_class_equivalents null-semantics
// section) and the Python reference (pull_github_data.py's UsageProfile.to_dict()) require,
// and that the fixture builders in test/fixtures.ts produce objects satisfying those types
// with overridable defaults.
//
// Scope is deliberately narrow: field names and the two null-semantics rules. Catalog
// validation, runner classification, and pricing math belong to catalog.test.ts and
// replay.test.ts, once catalog.ts/replay.ts exist.

import { describe, expect, it } from "vitest";
import { catalog, usageProfile, vendorEntry } from "./fixtures.js";

const USAGE_PROFILE_FIELDS = [
  "owner",
  "repo",
  "window_days",
  "sampled_days",
  "measured_minutes",
  "extrapolation_factor",
  "sampled_run_count",
  "sampled_job_count",
  "max_runs_used",
  "max_runs_auto",
  "repo_visibility",
  "window_possibly_truncated",
  "estimated_runs_per_day",
  "low_confidence",
  "per_class_minutes_sampled",
  "per_class_minutes_monthly",
] as const;

describe("usageProfile fixture", () => {
  it("has every field the plan's UsageProfile field list requires, with no overrides", () => {
    const profile = usageProfile();
    for (const field of USAGE_PROFILE_FIELDS) {
      expect(profile).toHaveProperty(field);
    }
    // and nothing extra masquerading as part of the shape
    expect(Object.keys(profile).sort()).toEqual([...USAGE_PROFILE_FIELDS].sort());
  });

  it("overriding one field leaves the rest at their defaults", () => {
    const base = usageProfile();
    const overridden = usageProfile({ sampled_days: 5 });

    expect(overridden.sampled_days).toBe(5);

    for (const field of USAGE_PROFILE_FIELDS) {
      if (field === "sampled_days") continue;
      expect(overridden[field]).toEqual(base[field]);
    }
  });

  it("per-class minutes maps are keyed dictionaries, not arrays", () => {
    const profile = usageProfile();
    expect(Array.isArray(profile.per_class_minutes_sampled)).toBe(false);
    expect(Array.isArray(profile.per_class_minutes_monthly)).toBe(false);
    expect(profile.per_class_minutes_sampled["linux-x64-default"]).toBeTypeOf("number");
  });
});

describe("catalog fixture", () => {
  it("with no argument, produces a PricingCatalog with at least one vendor entry", () => {
    const c = catalog();
    expect(c).toHaveProperty("catalog_version");
    expect(c).toHaveProperty("disclaimer");
    expect(c).toHaveProperty("vendors");
    expect(Object.keys(c.vendors).length).toBeGreaterThanOrEqual(1);
  });

  it("accepts caller-supplied vendor entries", () => {
    const custom = vendorEntry({ plan_tier: "Enterprise" });
    const c = catalog([["custom-vendor", custom]]);

    expect(Object.keys(c.vendors)).toEqual(["custom-vendor"]);
    expect(c.vendors["custom-vendor"]?.plan_tier).toBe("Enterprise");
  });
});

describe("base_monthly_cost null semantics", () => {
  it("keeps base_monthly_cost null rather than coercing it to 0", () => {
    const entry = vendorEntry({
      base_monthly_cost: null,
      base_cost_note: "Vendor charges an annual license fee that isn't a monthly figure.",
    });

    expect(entry.base_monthly_cost).toBeNull();
    // explicitly not coerced
    expect(entry.base_monthly_cost).not.toBe(0);
  });

  it("keeps base_monthly_cost 0 distinct from null when a vendor is verified free", () => {
    const entry = vendorEntry({ base_monthly_cost: 0 });
    expect(entry.base_monthly_cost).toBe(0);
    expect(entry.base_monthly_cost).not.toBeNull();
  });
});

describe("runner_class_equivalents null-vs-absent semantics", () => {
  it("distinguishes a class verified-not-offered (null) from a class nobody checked (absent)", () => {
    const entry = vendorEntry({
      runner_class_equivalents: {
        macos: null,
      },
    });

    const equivalents = entry.runner_class_equivalents;
    expect(equivalents).toBeDefined();

    // verified unavailable: key present, value null
    expect("macos" in (equivalents as object)).toBe(true);
    expect(equivalents?.macos).toBeNull();

    // nobody checked: key simply absent
    expect("windows-x64" in (equivalents as object)).toBe(false);
    expect(equivalents?.["windows-x64"]).toBeUndefined();
  });

  it("a mapped class carries a non-null string equivalent, distinct from both other states", () => {
    const entry = vendorEntry({
      runner_class_equivalents: {
        "linux-x64-default": "2 vCPU / 8 GB",
        macos: null,
      },
    });

    expect(entry.runner_class_equivalents?.["linux-x64-default"]).toBe("2 vCPU / 8 GB");
    expect(entry.runner_class_equivalents?.macos).toBeNull();
    expect("windows-arm64" in (entry.runner_class_equivalents as object)).toBe(false);
  });
});
