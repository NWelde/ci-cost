import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { isKnownRunnerClass, isLargerRunnerClass } from "./runnerClass.js";
import type { PricingCatalog, PricingModel, VendorEntry } from "./types.js";

// Resolved from this module's own location, never from cwd — once
// containerized, cwd belongs to the server process, not this package.
const PACKAGE_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const DEFAULT_CATALOG_PATH = join(PACKAGE_ROOT, "data", "pricing-catalog.json");

export class PricingCatalogError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "PricingCatalogError";
  }
}

// per_active_user_flat_plus_usage (a per-seat archetype) is deliberately
// absent: a per-seat cost isn't a function of the sampled usage profile, so
// no replay function could ever compute it. Accepting it here would let such
// a vendor pass validation with nothing downstream able to price it.
const ALLOWED_PRICING_MODELS: ReadonlySet<string> = new Set<PricingModel>([
  "per_minute_by_runner_class",
  "credit_based",
  "self_hosted_compute_estimate",
]);

const REQUIRED_VENDOR_FIELDS = [
  "pricing_model",
  "plan_tier",
  "source_url",
  "snapshot_date",
  "base_monthly_cost",
] as const;
const REQUIRED_VENDOR_STRING_FIELDS = ["pricing_model", "plan_tier", "source_url", "snapshot_date"] as const;
const REQUIRED_CATALOG_STRING_FIELDS = ["catalog_version", "disclaimer"] as const;

// Which field holds the per-runner-class rate mapping, per archetype. What
// the numbers mean differs (dollars per minute vs. credits per minute),
// which is why the field name does too.
const RATE_FIELD_BY_PRICING_MODEL: Record<PricingModel, "rates" | "credits_per_minute"> = {
  per_minute_by_runner_class: "rates",
  credit_based: "credits_per_minute",
  self_hosted_compute_estimate: "rates",
};

const DOLLARS_PER_MINUTE_PRICING_MODELS: ReadonlySet<PricingModel> = new Set([
  "per_minute_by_runner_class",
  "self_hosted_compute_estimate",
]);

let cachedCatalog: PricingCatalog | undefined;
let cachedCatalogPath: string | undefined;

export function loadPricingCatalog(path: string = DEFAULT_CATALOG_PATH): PricingCatalog {
  if (cachedCatalog && cachedCatalogPath === path) {
    return cachedCatalog;
  }

  let text: string;
  try {
    text = readFileSync(path, "utf-8");
  } catch {
    throw new PricingCatalogError(`Pricing catalog file not found: ${path}`);
  }

  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch (err) {
    throw new PricingCatalogError(`Pricing catalog ${path} is not valid JSON: ${(err as Error).message}`);
  }

  const catalog = validateCatalog(raw, path);
  cachedCatalog = catalog;
  cachedCatalogPath = path;
  return catalog;
}

export function validateCatalog(raw: unknown, path = "<catalog>"): PricingCatalog {
  if (typeof raw !== "object" || raw === null) {
    throw new PricingCatalogError(`Pricing catalog ${path} must be a JSON object, got ${typeof raw}.`);
  }
  const catalog = raw as Record<string, unknown>;

  for (const field of REQUIRED_CATALOG_STRING_FIELDS) {
    if (!(field in catalog)) {
      throw new PricingCatalogError(`Pricing catalog ${path} is missing '${field}'.`);
    }
    const value = catalog[field];
    if (typeof value !== "string" || value.trim() === "") {
      throw new PricingCatalogError(
        `Pricing catalog ${path} '${field}' must be a non-empty string, got ${JSON.stringify(value)}.`,
      );
    }
  }

  const vendors = catalog.vendors;
  if (typeof vendors !== "object" || vendors === null) {
    throw new PricingCatalogError(`Pricing catalog ${path} 'vendors' must be a JSON object.`);
  }
  const vendorEntries = Object.entries(vendors as Record<string, unknown>);
  if (vendorEntries.length === 0) {
    throw new PricingCatalogError(`Pricing catalog ${path} has no vendors.`);
  }

  const validatedVendors: Record<string, VendorEntry> = {};
  for (const [vendorName, vendor] of vendorEntries) {
    validatedVendors[vendorName] = validateVendorEntry(vendorName, vendor, path);
  }

  return {
    catalog_version: catalog.catalog_version as string,
    disclaimer: catalog.disclaimer as string,
    vendors: validatedVendors,
  };
}

function validateVendorEntry(vendorName: string, vendor: unknown, path: string): VendorEntry {
  if (typeof vendor !== "object" || vendor === null) {
    throw new PricingCatalogError(
      `Vendor ${JSON.stringify(vendorName)} in ${path} must be a JSON object, got ${typeof vendor}.`,
    );
  }
  const v = vendor as Record<string, unknown>;

  const missing = REQUIRED_VENDOR_FIELDS.filter((field) => !(field in v));
  if (missing.length > 0) {
    throw new PricingCatalogError(
      `Vendor ${JSON.stringify(vendorName)} in ${path} is missing required field(s): ${missing.join(", ")}.`,
    );
  }

  for (const field of REQUIRED_VENDOR_STRING_FIELDS) {
    const value = v[field];
    if (typeof value !== "string" || value.trim() === "") {
      throw new PricingCatalogError(
        `Vendor ${JSON.stringify(vendorName)} in ${path}: ${field} must be a non-empty string, got ${JSON.stringify(value)}.`,
      );
    }
  }

  const pricingModel = v.pricing_model as string;
  if (!ALLOWED_PRICING_MODELS.has(pricingModel)) {
    throw new PricingCatalogError(
      `Vendor ${JSON.stringify(vendorName)} in ${path} has unknown pricing_model ${JSON.stringify(pricingModel)}. ` +
        `Must be one of ${[...ALLOWED_PRICING_MODELS].sort().join(", ")}.`,
    );
  }
  const model = pricingModel as PricingModel;

  const rateField = RATE_FIELD_BY_PRICING_MODEL[model];
  if (!(rateField in v)) {
    throw new PricingCatalogError(
      `Vendor ${JSON.stringify(vendorName)} in ${path} has pricing_model ${JSON.stringify(pricingModel)} ` +
        `and so must define ${rateField}.`,
    );
  }
  const rateTable = validateRateTable(vendorName, v[rateField], rateField, path);

  if (model === "credit_based") {
    validateUsdPerCredit(vendorName, v, path);
  }

  if ("runner_class_equivalents" in v) {
    validateRunnerClassEquivalents(vendorName, v.runner_class_equivalents, rateTable, rateField, path);
  }

  validateBaseMonthlyCost(vendorName, v, path);

  return v as unknown as VendorEntry;
}

function validateRateTable(
  vendorName: string,
  rateTable: unknown,
  rateField: string,
  path: string,
): Record<string, number> {
  if (typeof rateTable !== "object" || rateTable === null) {
    throw new PricingCatalogError(
      `Vendor ${JSON.stringify(vendorName)} in ${path} ${rateField} must be a JSON object, got ${typeof rateTable}.`,
    );
  }
  const table = rateTable as Record<string, unknown>;
  const entries = Object.entries(table);
  if (entries.length === 0) {
    throw new PricingCatalogError(`Vendor ${JSON.stringify(vendorName)} in ${path} has an empty ${rateField} table.`);
  }

  for (const [runnerClass, rate] of entries) {
    if (typeof rate !== "number" || !Number.isFinite(rate) || rate < 0) {
      throw new PricingCatalogError(
        `Vendor ${JSON.stringify(vendorName)} in ${path}: ${rateField} for ${JSON.stringify(runnerClass)} ` +
          `is ${JSON.stringify(rate)} (must be a finite, non-negative number).`,
      );
    }
    // A rate keyed on a class classifyRunnerLabels can never emit can never
    // be charged against real usage — it is a silent no-op, not a price.
    if (!isKnownRunnerClass(runnerClass)) {
      throw new PricingCatalogError(
        `Vendor ${JSON.stringify(vendorName)} in ${path}: ${rateField} has an entry for ` +
          `${JSON.stringify(runnerClass)}, which is not a runner class classifyRunnerLabels can ever emit.`,
      );
    }
  }
  return table as Record<string, number>;
}

function validateUsdPerCredit(vendorName: string, vendor: Record<string, unknown>, path: string): void {
  if (!("usd_per_credit" in vendor)) {
    throw new PricingCatalogError(
      `Vendor ${JSON.stringify(vendorName)} in ${path} has pricing_model 'credit_based' and so must define usd_per_credit.`,
    );
  }
  const usdPerCredit = vendor.usd_per_credit;
  if (typeof usdPerCredit !== "number" || !Number.isFinite(usdPerCredit) || usdPerCredit <= 0) {
    throw new PricingCatalogError(
      `Vendor ${JSON.stringify(vendorName)} in ${path}: usd_per_credit is ${JSON.stringify(usdPerCredit)} ` +
        "(must be a finite, positive number).",
    );
  }
}

function validateRunnerClassEquivalents(
  vendorName: string,
  equivalents: unknown,
  rateTable: Record<string, number>,
  rateField: string,
  path: string,
): void {
  if (typeof equivalents !== "object" || equivalents === null) {
    throw new PricingCatalogError(
      `Vendor ${JSON.stringify(vendorName)} in ${path}: runner_class_equivalents must be a JSON object, got ${typeof equivalents}.`,
    );
  }
  const map = equivalents as Record<string, unknown>;

  for (const [runnerClass, native] of Object.entries(map)) {
    if (native === null) continue;
    if (typeof native !== "string" || native.trim() === "") {
      throw new PricingCatalogError(
        `Vendor ${JSON.stringify(vendorName)} in ${path}: runner_class_equivalents[${JSON.stringify(runnerClass)}] ` +
          `must be a non-empty string naming the vendor's own class, or null if the vendor has no equivalent. ` +
          `Got ${JSON.stringify(native)}.`,
      );
    }
  }

  // The equivalence map and the rate table have to describe the same set of
  // runner classes. A class mapped but left out of the rate table has no
  // price; a priced class missing from the map (including one only ever
  // mapped to null) has no record of what it was priced against, and is
  // indistinguishable from one nobody has mapped yet.
  const mappedClasses = new Set(
    Object.entries(map)
      .filter(([, native]) => native !== null)
      .map(([runnerClass]) => runnerClass),
  );
  const pricedClasses = new Set(Object.keys(rateTable));

  const mappedButUnpriced = [...mappedClasses].filter((rc) => !pricedClasses.has(rc)).sort();
  if (mappedButUnpriced.length > 0) {
    throw new PricingCatalogError(
      `Vendor ${JSON.stringify(vendorName)} in ${path}: runner class(es) ${JSON.stringify(mappedButUnpriced)} ` +
        `appear in runner_class_equivalents but have no entry in ${rateField}.`,
    );
  }

  const pricedButUnmapped = [...pricedClasses].filter((rc) => !mappedClasses.has(rc)).sort();
  if (pricedButUnmapped.length > 0) {
    throw new PricingCatalogError(
      `Vendor ${JSON.stringify(vendorName)} in ${path}: runner class(es) ${JSON.stringify(pricedButUnmapped)} ` +
        `are priced in ${rateField} but absent from runner_class_equivalents. Add the vendor's own class name, ` +
        "or null if the vendor has no equivalent.",
    );
  }
}

function validateBaseMonthlyCost(vendorName: string, vendor: Record<string, unknown>, path: string): void {
  const base = vendor.base_monthly_cost;

  if (base === null) {
    const note = vendor.base_cost_note;
    if (typeof note !== "string" || note.trim() === "") {
      throw new PricingCatalogError(
        `Vendor ${JSON.stringify(vendorName)} in ${path} has base_monthly_cost: null, which means a fixed fee ` +
          "exists but cannot be reduced to one number, and so must also define a non-empty base_cost_note " +
          "saying what that fee is.",
      );
    }
    return;
  }

  if (typeof base !== "number" || !Number.isFinite(base) || base < 0) {
    throw new PricingCatalogError(
      `Vendor ${JSON.stringify(vendorName)} in ${path}: base_monthly_cost is ${JSON.stringify(base)} ` +
        "(must be a finite, non-negative number, or null).",
    );
  }
}

export function getVendorEntry(catalog: PricingCatalog, vendor: string): VendorEntry {
  const entry = catalog.vendors[vendor];
  if (!entry) {
    throw new PricingCatalogError(
      `No vendor ${JSON.stringify(vendor)} in pricing catalog. Known vendors: ` +
        `${JSON.stringify(Object.keys(catalog.vendors).sort())}.`,
    );
  }
  return entry;
}

// Returns a {runner_class: dollars-per-minute} table. Only valid for
// archetypes already denominated in dollars per minute — a credit-based
// vendor's numbers are credits, not dollars, so returning them here would
// silently overstate its cost by orders of magnitude. Callers wanting to
// price any vendor should go through the replay layer instead.
export function rateTableFor(catalog: PricingCatalog, vendor: string): Record<string, number> {
  const entry = getVendorEntry(catalog, vendor);
  if (!DOLLARS_PER_MINUTE_PRICING_MODELS.has(entry.pricing_model)) {
    throw new PricingCatalogError(
      `Vendor ${JSON.stringify(vendor)} has pricing_model ${JSON.stringify(entry.pricing_model)}, which is not ` +
        "priced in dollars per minute, so it has no plain rate table.",
    );
  }
  if (!entry.rates) {
    throw new PricingCatalogError(`Vendor ${JSON.stringify(vendor)} in pricing catalog has no 'rates' table.`);
  }
  return entry.rates;
}

// The rate table to bill against, given whether the repo is public. Vendors
// bill public repos the same as private ones unless the catalog says
// otherwise, so this is the identity function for all but a vendor that
// declares a free tier. Zeroes only non-sized classes — GitHub gives away
// its standard hosted runners on public repos but bills larger runners
// there at the same rate as anywhere else. Returns the classes it zeroed,
// so the UI can say why a line is $0 instead of printing an unexplained
// zero.
export function rateTableForRepoVisibility(
  vendorEntry: VendorEntry,
  rateTable: Record<string, number>,
  repoVisibility: string | undefined,
): { effective: Record<string, number>; freeClasses: Set<string> } {
  if (repoVisibility !== "public" || !vendorEntry.standard_runners_free_for_public_repos) {
    return { effective: rateTable, freeClasses: new Set() };
  }

  const freeClasses = new Set(Object.keys(rateTable).filter((runnerClass) => !isLargerRunnerClass(runnerClass)));
  const effective: Record<string, number> = {};
  for (const [runnerClass, rate] of Object.entries(rateTable)) {
    effective[runnerClass] = freeClasses.has(runnerClass) ? 0 : rate;
  }
  return { effective, freeClasses };
}
