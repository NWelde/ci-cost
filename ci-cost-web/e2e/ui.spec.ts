import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { mockGraphqlResponse } from "./helpers/mockGraphql.js";

const FIXTURES_DIR = join(dirname(fileURLToPath(import.meta.url)), "fixtures");

function loadFixture(name: string) {
  return JSON.parse(readFileSync(join(FIXTURES_DIR, name), "utf8"));
}

const standardFixture = loadFixture("estimate.standard.json");
const lowConfidenceFixture = loadFixture("estimate.lowConfidence.json");
const excludedFixture = loadFixture("estimate.excluded.json");
const creditsFixture = loadFixture("estimate.credits.json");

async function submitRepo(page: Page, repo = "actions/checkout") {
  await page.getByPlaceholder("owner/repo").fill(repo);
  await page.getByRole("button", { name: "Estimate" }).click();
}

test.describe("idle state", () => {
  test("shows the input, window selector, Estimate button, and explanatory line", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByPlaceholder("owner/repo")).toBeVisible();
    await expect(page.getByRole("combobox")).toBeVisible();
    await expect(page.getByRole("button", { name: "Estimate" })).toBeVisible();
    await expect(
      page.getByText(
        "Reads the last 30 days of Actions runs and prices the measured minutes against every vendor in the catalog.",
      ),
    ).toBeVisible();
  });

  test("disables the Estimate button while a request is in flight", async ({ page }) => {
    await page.route("**/graphql", async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 500));
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(standardFixture) });
    });
    await page.goto("/");
    await submitRepo(page);
    await expect(page.getByRole("button", { name: "Estimate" })).toBeDisabled();
  });
});

test.describe("happy path, standard fixture", () => {
  test.beforeEach(async ({ page }) => {
    await mockGraphqlResponse(page, standardFixture);
    await page.goto("/");
    await submitRepo(page);
    await expect(page.getByRole("heading", { name: "Estimate for actions/checkout" })).toBeVisible();
  });

  test("shows the measured block from the fixture", async ({ page }) => {
    const profile = standardFixture.data.estimate.usageProfile;
    const summary = page.locator(".measured-summary");
    await expect(summary.getByText(String(profile.measuredMinutes), { exact: true })).toBeVisible();
    await expect(summary.getByText(String(profile.sampledDays), { exact: true })).toBeVisible();
    await expect(summary.getByText(String(profile.sampledRunCount), { exact: true })).toBeVisible();
    await expect(summary.getByText(String(profile.sampledJobCount), { exact: true })).toBeVisible();
    await expect(summary.getByText(profile.repoVisibility, { exact: true })).toBeVisible();
  });

  test("renders the extrapolation factor in the '×N to reach a month' form", async ({ page }) => {
    const profile = standardFixture.data.estimate.usageProfile;
    await expect(page.getByText(`×${profile.extrapolationFactor} to reach a month`)).toBeVisible();
  });

  test("renders one vendor row per vendor, in fixture order", async ({ page }) => {
    const vendors = standardFixture.data.estimate.vendors;
    const rows = page.locator(".vendor-row");
    await expect(rows).toHaveCount(vendors.length);
    const names = await rows.locator("button .font-display").allTextContents();
    expect(names).toEqual(vendors.map((v: { vendor: string }) => v.vendor));
  });
});

test.describe("the confidence bar", () => {
  test("solid/total width ratio equals 1/extrapolationFactor within 1%", async ({ page }) => {
    await mockGraphqlResponse(page, standardFixture);
    await page.goto("/");
    await submitRepo(page);

    const bar = page.getByTestId("confidence-bar").first();
    const solid = page.getByTestId("confidence-bar-solid").first();
    const barBox = await bar.boundingBox();
    const solidBox = await solid.boundingBox();
    if (!barBox || !solidBox) throw new Error("confidence bar did not render a bounding box");

    const actualRatio = solidBox.width / barBox.width;
    const expectedRatio = 1 / standardFixture.data.estimate.usageProfile.extrapolationFactor;
    expect(Math.abs(actualRatio - expectedRatio)).toBeLessThan(expectedRatio * 0.01);
  });

  test("standard and low-confidence fixtures produce visibly different ratios", async ({ page }) => {
    await mockGraphqlResponse(page, standardFixture);
    await page.goto("/");
    await submitRepo(page);
    const standardBar = await page.getByTestId("confidence-bar").first().boundingBox();
    const standardSolid = await page.getByTestId("confidence-bar-solid").first().boundingBox();
    const standardRatio = standardSolid!.width / standardBar!.width;

    await mockGraphqlResponse(page, lowConfidenceFixture);
    await submitRepo(page);
    await expect(page.getByRole("heading", { name: "Estimate for actions/checkout" })).toBeVisible();
    const lowBar = await page.getByTestId("confidence-bar").first().boundingBox();
    const lowSolid = await page.getByTestId("confidence-bar-solid").first().boundingBox();
    const lowRatio = lowSolid!.width / lowBar!.width;

    expect(Math.abs(standardRatio - lowRatio)).toBeGreaterThan(0.1);
  });

  test("windowPossiblyTruncated true shows the truncation tick, false does not", async ({ page }) => {
    await mockGraphqlResponse(page, standardFixture);
    await page.goto("/");
    await submitRepo(page);
    await expect(page.getByTestId("confidence-bar-tick").first()).toHaveCount(0);

    await mockGraphqlResponse(page, lowConfidenceFixture);
    await submitRepo(page);
    await expect(page.getByRole("heading", { name: "Estimate for actions/checkout" })).toBeVisible();
    await expect(page.getByTestId("confidence-bar-tick").first()).toBeVisible();
  });

  test("lowConfidence true drops the bar to 3px and mutes the vendor total", async ({ page }) => {
    await mockGraphqlResponse(page, lowConfidenceFixture);
    await page.goto("/");
    await submitRepo(page);

    const bar = page.getByTestId("confidence-bar").first();
    await expect(bar).toHaveCSS("height", "3px");

    const total = page.locator(".vendor-row-total").first();
    const color = await total.evaluate((el) => getComputedStyle(el).color);
    const inkMuted = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue("--ink-muted").trim(),
    );
    const expected = await page.evaluate((c) => {
      const probe = document.createElement("span");
      probe.style.color = c;
      document.body.appendChild(probe);
      const resolved = getComputedStyle(probe).color;
      probe.remove();
      return resolved;
    }, inkMuted);
    expect(color).toBe(expected);
  });
});

test.describe("vendor row meta line", () => {
  test("excludedMonthlyMinutes > 0 shows the can't-run label, a clean vendor shows none", async ({ page }) => {
    await mockGraphqlResponse(page, excludedFixture);
    await page.goto("/");
    await submitRepo(page);

    const cleanRow = page.locator(".vendor-row").filter({ hasText: "github-actions" });
    await expect(cleanRow.getByText("min/mo it can't run")).toHaveCount(0);
    await expect(cleanRow.getByText("has a fixed fee not priced here")).toHaveCount(0);
    await expect(cleanRow.getByText("unverified")).toHaveCount(0);

    const excludedRow = page.locator(".vendor-row").filter({ hasText: "depot" });
    await expect(excludedRow.getByText("min/mo it can't run")).toBeVisible();
  });

  test("hasUnmodeledFees shows the fixed-fee label", async ({ page }) => {
    await mockGraphqlResponse(page, standardFixture);
    await page.goto("/");
    await submitRepo(page);
    const row = page.locator(".vendor-row").filter({ hasText: "runs-on" });
    await expect(row.getByText("has a fixed fee not priced here")).toBeVisible();
  });

  test("needsVerification shows unverified", async ({ page }) => {
    await mockGraphqlResponse(page, standardFixture);
    await page.goto("/");
    await submitRepo(page);
    const row = page.locator(".vendor-row").filter({ hasText: "gitlab-ci" });
    await expect(row.getByText("unverified")).toBeVisible();
  });
});

test.describe("expansion", () => {
  test("rows start collapsed and expand on click, flipping aria-expanded", async ({ page }) => {
    await mockGraphqlResponse(page, standardFixture);
    await page.goto("/");
    await submitRepo(page);

    const row = page.locator(".vendor-row").filter({ hasText: "github-actions" });
    const toggle = row.getByRole("button").first();
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(row.locator("table")).toHaveCount(0);

    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expect(row.locator("table")).toBeVisible();
  });

  test("table rows match the fixture's lineItems, excluded rows render below with 'not available'", async ({ page }) => {
    await mockGraphqlResponse(page, excludedFixture);
    await page.goto("/");
    await submitRepo(page);

    const vendor = excludedFixture.data.estimate.vendors.find((v: { vendor: string }) => v.vendor === "depot");
    const row = page.locator(".vendor-row").filter({ hasText: "depot" });
    await row.getByRole("button").first().click();

    for (const item of vendor.lineItems) {
      const tr = row.locator("tbody tr", { hasText: item.runnerClass });
      await expect(tr).toContainText(String(item.monthlyMinutes));
      await expect(tr).toContainText(String(item.ratePerMinute));
      await expect(tr).toContainText(String(item.monthlyCost));
    }
    for (const item of vendor.excludedLineItems) {
      const tr = row.locator("tbody tr", { hasText: item.runnerClass });
      await expect(tr).toContainText("not available");
    }
  });

  test("baseCostNote renders when present", async ({ page }) => {
    await mockGraphqlResponse(page, standardFixture);
    await page.goto("/");
    await submitRepo(page);
    const row = page.locator(".vendor-row").filter({ hasText: "github-actions" });
    await row.getByRole("button").first().click();
    const note = standardFixture.data.estimate.vendors.find((v: { vendor: string }) => v.vendor === "github-actions")
      .baseCostNote;
    await expect(row.getByText(note)).toBeVisible();
  });

  test("a credit-priced vendor shows credit columns, a per-minute vendor does not", async ({ page }) => {
    await mockGraphqlResponse(page, creditsFixture);
    await page.goto("/");
    await submitRepo(page);

    const creditRow = page.locator(".vendor-row").filter({ hasText: "starsling" });
    await creditRow.getByRole("button").first().click();
    await expect(creditRow.getByText("Credits (per min / per month)")).toBeVisible();

    const plainRow = page.locator(".vendor-row").filter({ hasText: "github-actions" });
    await plainRow.getByRole("button").first().click();
    await expect(plainRow.getByText("Credits (per min / per month)")).toHaveCount(0);
  });
});

test.describe("arithmetic consistency", () => {
  test("sum of line-item costs plus base fee equals the displayed total, for every expanded vendor", async ({
    page,
  }) => {
    await mockGraphqlResponse(page, standardFixture);
    await page.goto("/");
    await submitRepo(page);

    for (const vendor of standardFixture.data.estimate.vendors) {
      const row = page.locator(".vendor-row").filter({ hasText: vendor.vendor }).first();
      await row.getByRole("button").first().click();

      const lineItemCosts: string[] = await row.locator("tbody tr:not(.excluded) td:nth-child(4)").allTextContents();
      const sum = lineItemCosts.reduce((acc, text) => acc + Number(text), 0) + (vendor.baseMonthlyCost ?? 0);
      const displayedTotal = Number(await row.locator(".vendor-row-total").innerText());
      expect(Math.abs(sum - displayedTotal)).toBeLessThan(0.005);
    }
  });
});

test.describe("copy", () => {
  test("footer shows the disclaimer and catalog version from the fixture", async ({ page }) => {
    await mockGraphqlResponse(page, standardFixture);
    await page.goto("/");
    await submitRepo(page);
    const estimate = standardFixture.data.estimate;
    await expect(page.getByText(estimate.disclaimer)).toBeVisible();
    await expect(page.getByText(`catalog v${estimate.catalogVersion}`)).toBeVisible();
  });

  test("low-confidence fixture renders the banner naming the multiplier", async ({ page }) => {
    await mockGraphqlResponse(page, lowConfidenceFixture);
    await page.goto("/");
    await submitRepo(page);
    const profile = lowConfidenceFixture.data.estimate.usageProfile;
    await expect(
      page.getByText(
        `Sampled ${profile.sampledDays} days of history. Monthly figures are that sample multiplied by ${profile.extrapolationFactor}.`,
      ),
    ).toBeVisible();
  });
});
