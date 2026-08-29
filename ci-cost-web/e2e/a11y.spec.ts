import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { mockGraphqlResponse } from "./helpers/mockGraphql.js";

const FIXTURES_DIR = join(dirname(fileURLToPath(import.meta.url)), "fixtures");
const standardFixture = JSON.parse(readFileSync(join(FIXTURES_DIR, "estimate.standard.json"), "utf8"));

async function expectResults(page: import("@playwright/test").Page) {
  await expect(
    page.getByRole("heading", { name: /actions\/checkout burned 69 CI minutes over/i }),
  ).toBeVisible();
}

test("idle state has zero wcag2a/wcag2aa violations", async ({ page }) => {
  await page.goto("/");
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(results.violations).toEqual([]);
});

test("rendered result has zero wcag2a/wcag2aa violations", async ({ page }) => {
  await mockGraphqlResponse(page, standardFixture);
  await page.goto("/");
  await page.getByPlaceholder("owner/repo").fill("actions/checkout");
  await page.getByRole("button", { name: "Estimate" }).click();
  await expectResults(page);
  await page.evaluate(async () => {
    await Promise.all(document.getAnimations().map((animation) => animation.finished));
  });

  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(results.violations).toEqual([]);
});

test("keyboard-only pass: input -> window selector -> Estimate -> first vendor row -> expand/collapse", async ({
  page,
}) => {
  await mockGraphqlResponse(page, standardFixture);
  await page.goto("/");

  await expect(page.getByPlaceholder("owner/repo")).toBeFocused();
  await page.keyboard.type("actions/checkout");

  await page.keyboard.press("Tab");
  await expect(page.getByRole("combobox")).toBeFocused();

  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Estimate" })).toBeFocused();
  await page.keyboard.press("Enter");

  await expectResults(page);

  const firstToggle = page.locator(".vendor-row").first().getByRole("button").first();
  await firstToggle.focus();
  await expect(firstToggle).toBeFocused();

  await page.keyboard.press("Enter");
  await expect(firstToggle).toHaveAttribute("aria-expanded", "true");

  await page.keyboard.press("Enter");
  await expect(firstToggle).toHaveAttribute("aria-expanded", "false");
});

test("reduced motion: row transition duration computes to 0s", async ({ browser }) => {
  const context = await browser.newContext({ reducedMotion: "reduce" });
  const page = await context.newPage();
  await mockGraphqlResponse(page, standardFixture);
  await page.goto("/");
  await page.getByPlaceholder("owner/repo").fill("actions/checkout");
  await page.getByRole("button", { name: "Estimate" }).click();
  await expectResults(page);

  const toggle = page.locator(".vendor-row").first().getByRole("button").first();
  const duration = await toggle.evaluate((el) => getComputedStyle(el).transitionDuration);
  expect(duration).toBe("0s");

  await context.close();
});

test("at 360px, the page never scrolls horizontally", async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 360, height: 740 } });
  const page = await context.newPage();
  await mockGraphqlResponse(page, standardFixture);
  await page.goto("/");
  await page.getByPlaceholder("owner/repo").fill("actions/checkout");
  await page.getByRole("button", { name: "Estimate" }).click();
  await expectResults(page);

  const [scrollWidth, clientWidth] = await page.evaluate(() => [
    document.documentElement.scrollWidth,
    document.documentElement.clientWidth,
  ]);
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);

  await context.close();
});
