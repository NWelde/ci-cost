import { describe, expect, it } from "vitest";
import {
  PricingCatalogError,
  getVendorEntry,
  loadPricingCatalog,
  rateTableForRepoVisibility,
  validateCatalog,
} from "../src/catalog.js";
import { catalog as buildCatalog, vendorEntry } from "./fixtures.js";

describe("loadPricingCatalog", () => {
  it("loads and validates the bundled snapshot", () => {
    const loaded = loadPricingCatalog();
    expect(loaded.catalog_version).toBeTruthy();
    expect(Object.keys(loaded.vendors).length).toBeGreaterThan(0);
  });

  it("every vendor in the snapshot has an ISO snapshot_date and an https source_url", () => {
    const loaded = loadPricingCatalog();
    for (const [id, vendor] of Object.entries(loaded.vendors)) {
      expect(vendor.snapshot_date, id).toMatch(/^\d{4}-\d{2}-\d{2}$/);
      expect(vendor.source_url, id).toMatch(/^https:\/\//);
    }
  });
});

describe("validateCatalog", () => {
  it("accepts base_monthly_cost: null", () => {
    const raw = buildCatalog({ v: vendorEntry({ base_monthly_cost: null }) });
    expect(() => validateCatalog(raw)).not.toThrow();
  });

  it("rejects a rate keyed on a class the classifier can never emit", () => {
    const raw = buildCatalog({ v: vendorEntry({ rates: { bogus: 0.01 } }) });
    expect(() => validateCatalog(raw)).toThrow(PricingCatalogError);
  });

  it("rejects a non-finite or negative rate", () => {
    const raw = buildCatalog({ v: vendorEntry({ rates: { "linux-x64-default": -1 } }) });
    expect(() => validateCatalog(raw)).toThrow(PricingCatalogError);
  });

  it("rejects a pricing_model outside the three archetypes", () => {
    const raw = buildCatalog({
      // @ts-expect-error deliberately invalid for the test
      v: vendorEntry({ pricing_model: "per_active_user_flat_plus_usage" }),
    });
    expect(() => validateCatalog(raw)).toThrow(PricingCatalogError);
  });

  it("rejects credit_based without a finite non-negative usd_per_credit", () => {
    const raw = buildCatalog({ v: vendorEntry({ pricing_model: "credit_based" }) });
    expect(() => validateCatalog(raw)).toThrow(PricingCatalogError);
  });

  it("rejects a class both priced and mapped to null", () => {
    const raw = buildCatalog({
      v: vendorEntry({
        rates: { "linux-x64-default": 0.006 },
        runner_class_equivalents: { "linux-x64-default": null },
      }),
    });
    expect(() => validateCatalog(raw)).toThrow(PricingCatalogError);
  });

  it("rejects a vendor missing plan_tier, source_url, or snapshot_date", () => {
    const raw = buildCatalog({
      // @ts-expect-error deliberately missing for the test
      v: { ...vendorEntry(), plan_tier: undefined },
    });
    expect(() => validateCatalog(raw)).toThrow(PricingCatalogError);
  });
});

describe("getVendorEntry", () => {
  it("returns the entry by id", () => {
    const c = buildCatalog({ v: vendorEntry() });
    expect(getVendorEntry(c, "v")).toBe(c.vendors.v);
  });

  it("throws for an unknown vendor id", () => {
    const c = buildCatalog({ v: vendorEntry() });
    expect(() => getVendorEntry(c, "nope")).toThrow(PricingCatalogError);
  });
});

describe("rateTableForRepoVisibility", () => {
  it("zeroes only non-sized classes on a public repo when the vendor opts in", () => {
    const entry = vendorEntry({
      standard_runners_free_for_public_repos: true,
      rates: { "linux-x64-default": 0.006, "linux-x64-8-core": 0.02 },
    });
    const { effective, freeClasses } = rateTableForRepoVisibility(
      entry,
      entry.rates,
      "public",
    );
    expect(effective["linux-x64-default"]).toBe(0);
    expect(effective["linux-x64-8-core"]).toBe(0.02);
    expect(freeClasses).toEqual(["linux-x64-default"]);
  });

  it("does not zero anything on a private repo", () => {
    const entry = vendorEntry({ standard_runners_free_for_public_repos: true });
    const { effective, freeClasses } = rateTableForRepoVisibility(
      entry,
      entry.rates,
      "private",
    );
    expect(effective).toEqual(entry.rates);
    expect(freeClasses).toEqual([]);
  });

  it("does not zero anything for a vendor without the free-tier flag", () => {
    const entry = vendorEntry();
    const { effective, freeClasses } = rateTableForRepoVisibility(
      entry,
      entry.rates,
      "public",
    );
    expect(effective).toEqual(entry.rates);
    expect(freeClasses).toEqual([]);
  });
});
