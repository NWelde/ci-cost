import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { isKnownRunnerClass, isLargerRunnerClass } from "./runnerClass.js";
import type { PricingCatalog, PricingModel, RepoVisibility, VendorEntry } from "./types.js";

const PRICING_MODELS: readonly PricingModel[] = [
  "per_minute_by_runner_class",
  "credit_based",
  "self_hosted_compute_estimate",
];

export class PricingCatalogError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "PricingCatalogError";
  }
}

let cached: PricingCatalog | undefined;

// Resolved from import.meta.url, never cwd: once containerized, cwd belongs
// to the server process, not this package.
function defaultCatalogPath(): string {
  const here = dirname(fileURLToPath(import.meta.url));
  return join(here, "..", "data", "pricing-catalog.json");
}

export function loadPricingCatalog(path?: string): PricingCatalog {
  if (!path && cached) return cached;
  const resolvedPath = path ?? defaultCatalogPath();
  const raw: unknown = JSON.parse(readFileSync(resolvedPath, "utf8"));
  const validated = validateCatalog(raw);
  if (!path) cached = validated;
  return validated;
}

export function validateCatalog(raw: unknown): PricingCatalog {
  if (typeof raw !== "object" || raw === null) {
    throw new PricingCatalogError("Catalog must be an object.");
  }
  const candidate = raw as Partial<PricingCatalog>;
  if (typeof candidate.catalog_version !== "string") {
    throw new PricingCatalogError("Catalog is missing catalog_version.");
  }
  if (typeof candidate.disclaimer !== "string") {
    throw new PricingCatalogError("Catalog is missing disclaimer.");
  }
  if (typeof candidate.vendors !== "object" || candidate.vendors === null) {
    throw new PricingCatalogError("Catalog is missing vendors.");
  }

  for (const [id, entry] of Object.entries(candidate.vendors)) {
    validateVendorEntry(id, entry);
  }

  return candidate as PricingCatalog;
}

function validateVendorEntry(id: string, entry: VendorEntry): void {
  if (!entry.plan_tier || !entry.source_url || !entry.snapshot_date) {
    throw new PricingCatalogError(
      `Vendor "${id}" is missing plan_tier, source_url, or snapshot_date.`,
    );
  }
  if (!PRICING_MODELS.includes(entry.pricing_model)) {
    throw new PricingCatalogError(
      `Vendor "${id}" has an unrecognized pricing_model "${String(entry.pricing_model)}". ` +
        "A per-seat cost is not a function of the sampled profile and cannot be priced here.",
    );
  }
  if (entry.pricing_model === "credit_based") {
    const rate = entry.usd_per_credit;
    if (typeof rate !== "number" || !Number.isFinite(rate) || rate < 0) {
      throw new PricingCatalogError(
        `Vendor "${id}" is credit_based but has no finite, non-negative usd_per_credit.`,
      );
    }
  }
  if (entry.base_monthly_cost !== null && typeof entry.base_monthly_cost !== "number") {
    throw new PricingCatalogError(`Vendor "${id}" has an invalid base_monthly_cost.`);
  }

  for (const [runnerClass, rate] of Object.entries(entry.rates ?? {})) {
    if (!isKnownRunnerClass(runnerClass)) {
      throw new PricingCatalogError(
        `Vendor "${id}" rates a class "${runnerClass}" the classifier can never emit.`,
      );
    }
    if (typeof rate !== "number" || !Number.isFinite(rate) || rate < 0) {
      throw new PricingCatalogError(
        `Vendor "${id}" has a non-finite or negative rate for "${runnerClass}".`,
      );
    }
    if (entry.runner_class_equivalents?.[runnerClass] === null) {
      throw new PricingCatalogError(
        `Vendor "${id}" both prices "${runnerClass}" and marks it verified-unavailable.`,
      );
    }
  }
}

export function getVendorEntry(catalog: PricingCatalog, id: string): VendorEntry {
  const entry = catalog.vendors[id];
  if (!entry) {
    throw new PricingCatalogError(`No vendor "${id}" in this catalog.`);
  }
  return entry;
}

export function rateTableFor(vendorEntry: VendorEntry): Record<string, number> {
  return vendorEntry.rates;
}

// Zeroes only non-sized classes, and only when the repo is public and the
// vendor sets standard_runners_free_for_public_repos. Returns the zeroed set
// so the caller can say why a line is $0 instead of printing an unexplained
// zero.
export function rateTableForRepoVisibility(
  vendorEntry: VendorEntry,
  rateTable: Record<string, number>,
  repoVisibility: RepoVisibility,
): { effective: Record<string, number>; freeClasses: string[] } {
  if (repoVisibility !== "public" || !vendorEntry.standard_runners_free_for_public_repos) {
    return { effective: rateTable, freeClasses: [] };
  }
  const effective: Record<string, number> = {};
  const freeClasses: string[] = [];
  for (const [runnerClass, rate] of Object.entries(rateTable)) {
    if (isLargerRunnerClass(runnerClass)) {
      effective[runnerClass] = rate;
    } else {
      effective[runnerClass] = 0;
      freeClasses.push(runnerClass);
    }
  }
  return { effective, freeClasses };
}
