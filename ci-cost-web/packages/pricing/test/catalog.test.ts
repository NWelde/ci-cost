// Tests for src/catalog.ts, ported line-for-line in behavior from the Python
// reference's load_pricing_catalog.py (PricingCatalogError, validate_pricing_catalog,
// validate_vendor_entry, validate_base_monthly_cost, validate_rate_table,
// validate_usd_per_credit, validate_runner_class_equivalents,
// rate_table_for_repo_visibility). See that file for the exact rejection
// conditions being matched here.
//
// src/catalog.ts does not exist yet, so this file currently fails at
// module-resolution time — that is the expected state until it's built.

import { describe, expect, it } from "vitest";
import {
  PricingCatalogError,
  loadPricingCatalog,
  validateCatalog,
  getVendorEntry,
  rateTableFor,
  rateTableForRepoVisibility,
} from "../src/catalog.js";
import { isKnownRunnerClass } from "../src/runnerClass.js";
import { catalog, vendorEntry } from "./fixtures.js";
import type { PricingCatalog, VendorEntry } from "../src/types.js";

const BUNDLED_CATALOG_PATH = new URL(
  "../data/pricing-catalog.json",
  import.meta.url,
).pathname;

function expectPricingCatalogError(fn: () => unknown, messageIncludes?: string): void {
  let thrown: unknown;
  try {
    fn();
  } catch (err) {
    thrown = err;
  }
  expect(thrown).toBeInstanceOf(PricingCatalogError);
  if (messageIncludes) {
    expect((thrown as Error).message).toContain(messageIncludes);
  }
}

describe("validateCatalog rejections", () => {
  it("rejects a rate keyed on a class classifyRunnerLabels can never emit", () => {
    // "linux-x64" (unsuffixed, no "-default") is not a class the classifier
    // ever produces — only "linux-x64-default" or a "-N-core" sized variant.
    const bad = catalog([
      ["example-vendor", vendorEntry({ rates: { "linux-x64": 0.004 } })],
    ]);
    expectPricingCatalogError(() => validateCatalog(bad));
  });

  it("rejects a negative rate", () => {
    const bad = catalog([
      ["example-vendor", vendorEntry({ rates: { "linux-x64-default": -0.001 } })],
    ]);
    expectPricingCatalogError(() => validateCatalog(bad), "linux-x64-default");
  });

  it("rejects a non-finite rate", () => {
    const bad = catalog([
      ["example-vendor", vendorEntry({ rates: { "linux-x64-default": Infinity } })],
    ]);
    expectPricingCatalogError(() => validateCatalog(bad), "linux-x64-default");
  });

  it("rejects a pricing_model outside the three archetypes", () => {
    const bad = catalog([
      [
        "example-vendor",
        vendorEntry({
          // Cast through unknown: this is deliberately not a legal PricingModel.
          pricing_model: "per_active_user_flat_plus_usage" as unknown as VendorEntry["pricing_model"],
        }),
      ],
    ]);
    expectPricingCatalogError(() => validateCatalog(bad), "per_active_user_flat_plus_usage");
  });

  it("rejects credit_based with no usd_per_credit", () => {
    const bad = catalog([
      [
        "example-vendor",
        vendorEntry({
          pricing_model: "credit_based",
          rates: undefined,
          credits_per_minute: { "linux-x64-default": 2 },
        }),
      ],
    ]);
    expectPricingCatalogError(() => validateCatalog(bad), "usd_per_credit");
  });

  it("rejects credit_based with a non-finite or negative usd_per_credit", () => {
    const bad = catalog([
      [
        "example-vendor",
        vendorEntry({
          pricing_model: "credit_based",
          rates: undefined,
          credits_per_minute: { "linux-x64-default": 2 },
          usd_per_credit: -1,
        }),
      ],
    ]);
    expectPricingCatalogError(() => validateCatalog(bad), "usd_per_credit");
  });

  it("rejects credit_based with usd_per_credit of zero (must be positive, not just non-negative)", () => {
    const bad = catalog([
      [
        "example-vendor",
        vendorEntry({
          pricing_model: "credit_based",
          rates: undefined,
          credits_per_minute: { "linux-x64-default": 2 },
          usd_per_credit: 0,
        }),
      ],
    ]);
    expectPricingCatalogError(() => validateCatalog(bad), "usd_per_credit");
  });

  it("rejects a class both priced and mapped to null in runner_class_equivalents", () => {
    const bad = catalog([
      [
        "example-vendor",
        vendorEntry({
          rates: { "linux-x64-default": 0.004 },
          runner_class_equivalents: { "linux-x64-default": null },
        }),
      ],
    ]);
    expectPricingCatalogError(() => validateCatalog(bad), "linux-x64-default");
  });

  it.each(["plan_tier", "source_url", "snapshot_date"] as const)(
    "rejects a vendor missing %s",
    (field) => {
      const entry = vendorEntry();
      const incomplete = { ...entry } as Partial<VendorEntry>;
      delete incomplete[field];
      const bad = catalog([["example-vendor", incomplete as VendorEntry]]);
      expectPricingCatalogError(() => validateCatalog(bad), field);
    },
  );
});

describe("validateCatalog acceptances", () => {
  it("accepts base_monthly_cost: null with a base_cost_note", () => {
    const good = catalog([
      [
        "example-vendor",
        vendorEntry({
          base_monthly_cost: null,
          base_cost_note: "Charges an annual license fee in EUR; not stateable as one USD figure.",
        }),
      ],
    ]);
    expect(() => validateCatalog(good)).not.toThrow();
    const validated = validateCatalog(good) as PricingCatalog;
    expect(validated.vendors["example-vendor"]?.base_monthly_cost).toBeNull();
  });
});

describe("bundled snapshot", () => {
  it("loads and validates without throwing", () => {
    expect(() => loadPricingCatalog(BUNDLED_CATALOG_PATH)).not.toThrow();
    const loaded = loadPricingCatalog(BUNDLED_CATALOG_PATH);
    expect(Object.keys(loaded.vendors).length).toBeGreaterThan(0);
  });

  it("loads from the default (bundled) path when called with no argument", () => {
    expect(() => loadPricingCatalog()).not.toThrow();
  });

  it("every vendor has an ISO snapshot_date and an https source_url", () => {
    const loaded = loadPricingCatalog(BUNDLED_CATALOG_PATH);
    for (const [vendorId, vendor] of Object.entries(loaded.vendors)) {
      expect(vendor.snapshot_date, vendorId).toMatch(/^\d{4}-\d{2}-\d{2}$/);
      expect(vendor.source_url.startsWith("https://"), `${vendorId} source_url`).toBe(true);
    }
  });

  it("every rate key is a class isKnownRunnerClass accepts", () => {
    const loaded = loadPricingCatalog(BUNDLED_CATALOG_PATH);
    for (const [vendorId, vendor] of Object.entries(loaded.vendors)) {
      const rateTable = vendor.rates ?? vendor.credits_per_minute ?? {};
      for (const runnerClass of Object.keys(rateTable)) {
        expect(isKnownRunnerClass(runnerClass), `${vendorId}: ${runnerClass}`).toBe(true);
      }
    }
  });
});

describe("getVendorEntry / rateTableFor", () => {
  it("getVendorEntry returns the named vendor's entry", () => {
    const c = catalog([["example-vendor", vendorEntry()]]);
    const entry = getVendorEntry(c, "example-vendor");
    expect(entry.pricing_model).toBe("per_minute_by_runner_class");
  });

  it("getVendorEntry throws PricingCatalogError for an unknown vendor", () => {
    const c = catalog([["example-vendor", vendorEntry()]]);
    expectPricingCatalogError(() => getVendorEntry(c, "nonexistent-vendor"), "nonexistent-vendor");
  });

  it("rateTableFor returns the dollars-per-minute rate table for a per-minute vendor", () => {
    const c = catalog([
      ["example-vendor", vendorEntry({ rates: { "linux-x64-default": 0.004 } })],
    ]);
    expect(rateTableFor(c, "example-vendor")).toEqual({ "linux-x64-default": 0.004 });
  });

  it("rateTableFor throws for a credit_based vendor (not denominated in dollars/minute)", () => {
    const c = catalog([
      [
        "example-vendor",
        vendorEntry({
          pricing_model: "credit_based",
          rates: undefined,
          credits_per_minute: { "linux-x64-default": 2 },
          usd_per_credit: 0.01,
        }),
      ],
    ]);
    expectPricingCatalogError(() => rateTableFor(c, "example-vendor"));
  });
});

describe("rateTableForRepoVisibility", () => {
  it("does not zero anything for a private repo, even with the free-tier flag set", () => {
    const entry = vendorEntry({ standard_runners_free_for_public_repos: true });
    const rateTable = { "linux-x64-default": 0.004, "linux-x64-8-core": 0.016 };
    const { effective, freeClasses } = rateTableForRepoVisibility(entry, rateTable, "private");
    expect(effective).toEqual(rateTable);
    expect(freeClasses.size).toBe(0);
  });

  it("does not zero anything for a public repo when the vendor has no free-tier flag", () => {
    const entry = vendorEntry({ standard_runners_free_for_public_repos: undefined });
    const rateTable = { "linux-x64-default": 0.004, "linux-x64-8-core": 0.016 };
    const { effective, freeClasses } = rateTableForRepoVisibility(entry, rateTable, "public");
    expect(effective).toEqual(rateTable);
    expect(freeClasses.size).toBe(0);
  });

  it("zeroes only non-sized classes for a public repo when the vendor's flag is set", () => {
    const entry = vendorEntry({ standard_runners_free_for_public_repos: true });
    const rateTable = {
      "linux-x64-default": 0.004,
      "linux-x64-8-core": 0.016,
      "macos": 0.08,
    };
    const { effective, freeClasses } = rateTableForRepoVisibility(entry, rateTable, "public");
    expect(effective).toEqual({
      "linux-x64-default": 0,
      "linux-x64-8-core": 0.016,
      "macos": 0,
    });
    expect(freeClasses).toEqual(new Set(["linux-x64-default", "macos"]));
  });

  it("returns an empty freeClasses set when the rate table has only sized classes", () => {
    const entry = vendorEntry({ standard_runners_free_for_public_repos: true });
    const rateTable = { "linux-x64-8-core": 0.016, "linux-x64-16-core": 0.032 };
    const { effective, freeClasses } = rateTableForRepoVisibility(entry, rateTable, "public");
    expect(effective).toEqual(rateTable);
    expect(freeClasses.size).toBe(0);
  });
});
