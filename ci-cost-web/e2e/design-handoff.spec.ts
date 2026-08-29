import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

const FIXTURES_DIR = join(dirname(fileURLToPath(import.meta.url)), "fixtures");
const standardFixture = JSON.parse(
  readFileSync(join(FIXTURES_DIR, "estimate.standard.json"), "utf8"),
);
const lowConfidenceFixture = JSON.parse(
  readFileSync(join(FIXTURES_DIR, "estimate.lowConfidence.json"), "utf8"),
);

test.use({
  viewport: { width: 1440, height: 1024 },
  video: { mode: "on", size: { width: 1440, height: 1024 } },
});

test("recorded walkthrough matches the design handoff across every UI state", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "desktop", "One canonical 1440px design recording is sufficient.");

  let responseBody: unknown = standardFixture;
  let responseDelayMs = 500;
  await page.route("**/graphql", async (route) => {
    if (responseDelayMs > 0) {
      await new Promise((resolve) => setTimeout(resolve, responseDelayMs));
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(responseBody),
    });
  });

  await test.step("idle state uses the handoff shell, focused query, examples, and empty confidence bar", async () => {
    await page.goto("/");

    await expect(page.getByText("ci-cost", { exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "What does this repo's CI cost?" })).toBeVisible();
    await expect(page.getByText(/measures the Actions minutes this repository actually used/i)).toBeVisible();
    await expect(page.getByTestId("idle-confidence-bar")).toBeVisible();

    const input = page.getByPlaceholder("owner/repo");
    await expect(input).toBeFocused();
    await expect(input).toHaveCSS("border-color", "rgb(192, 140, 255)");
    await expect(page.getByRole("combobox", { name: "Window, in days" })).toHaveValue("30");
    await expect(page.getByRole("button", { name: "Estimate" })).toBeVisible();

    const rootTokens = await page.evaluate(() => {
      const styles = getComputedStyle(document.documentElement);
      return ["--bg", "--surface", "--ink", "--accent", "--excluded", "--verify"].map((name) =>
        styles.getPropertyValue(name).trim().toUpperCase(),
      );
    });
    expect(rootTokens).toEqual(["#08070C", "#100D18", "#EDE9F5", "#C08CFF", "#E8735C", "#E2B341"]);

    await page.getByRole("button", { name: "Use example actions/checkout" }).click();
    await expect(input).toHaveValue("actions/checkout");
    await page.getByRole("combobox", { name: "Window, in days" }).selectOption("90");
    await expect(page.getByRole("combobox", { name: "Window, in days" })).toHaveValue("90");
    await page.getByRole("combobox", { name: "Window, in days" }).selectOption("30");
    await page.waitForTimeout(650);
  });

  await test.step("loading state communicates activity without pretending to know progress", async () => {
    await page.getByRole("button", { name: "Estimate" }).click();
    await expect(page.getByText("Sampling run history…", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Estimate" })).toBeDisabled();
    await expect(page.getByRole("progressbar")).toHaveCount(0);
    await page.waitForTimeout(350);
  });

  await test.step("results state formats measured facts, caveats, totals, ties, and confidence", async () => {
    const estimate = standardFixture.data.estimate;
    const profile = estimate.usageProfile;
    const repoName = `${profile.owner}/${profile.repo}`;

    await expect(
      page.getByRole("heading", {
        name: `${repoName} burned 69 CI minutes over 27.3 days`,
      }),
    ).toBeVisible();
    await expect(page.getByText("catalog v0.3.0", { exact: true }).first()).toBeVisible();
    await expect(
      page.getByText("measured over 27.3 days · 58 runs · 77 jobs · public repo", { exact: true }),
    ).toBeVisible();
    await expect(page.getByText("Every total below is that measurement ×1.1", { exact: true })).toBeVisible();
    await expect(page.getByText("Order is for output stability, not a ranking.", { exact: true })).toBeVisible();

    const bar = page.getByTestId("confidence-bar").first();
    const solid = page.getByTestId("confidence-bar-solid").first();
    await expect(bar).toHaveCSS("height", "18px");
    await solid.evaluate((element) => Promise.all(element.getAnimations().map((animation) => animation.finished)));
    const [barBox, solidBox] = await Promise.all([bar.boundingBox(), solid.boundingBox()]);
    if (!barBox || !solidBox) throw new Error("confidence bar did not render");
    expect(solidBox.width / barBox.width).toBeCloseTo(1 / profile.extrapolationFactor, 2);

    await expect(page.locator(".vendor-row")).toHaveCount(estimate.vendors.length);
    const githubRow = page.locator(".vendor-row").filter({ hasText: "github-actions" });
    await expect(githubRow.getByText("$0.00", { exact: true })).toBeVisible();
    await expect(githubRow.getByText("FREE TIER", { exact: true })).toBeVisible();

    const runsOnRow = page.locator(".vendor-row").filter({ hasText: "runs-on" });
    await expect(runsOnRow.getByText("FLOOR, NOT A TOTAL", { exact: true })).toBeVisible();
    await expect(runsOnRow.getByText("NOT LIKE-FOR-LIKE", { exact: true })).toBeVisible();

    await expect(page.getByText(/2 vendors price this workload identically/i)).toBeVisible();
    await expect(page.locator(".vendor-row").filter({ hasText: "ubicloud" }).getByText("UNVERIFIED", { exact: true })).toBeVisible();

    const starslingToggle = page.getByRole("button", { name: /starsling/ });
    await expect(starslingToggle).toHaveAttribute("aria-expanded", "true");
    await expect(starslingToggle).toHaveAttribute("aria-controls", /vendor-panel-starsling/);
    await expect(page.locator("#vendor-panel-starsling")).toBeVisible();
    await expect(page.locator("#vendor-panel-starsling").getByRole("table")).toBeVisible();
    await expect(page.getByText(estimate.disclaimer, { exact: true })).toBeVisible();

    const blacksmithRow = page.locator(".vendor-row").filter({ hasText: "blacksmith" });
    await blacksmithRow.hover();
    await expect(blacksmithRow.locator(".vendor-row-strip")).toHaveCSS("background-color", "rgb(192, 140, 255)");
    await blacksmithRow.getByRole("button").click();
    await expect(blacksmithRow.getByRole("button")).toHaveAttribute("aria-expanded", "true");
    await expect(starslingToggle).toHaveAttribute("aria-expanded", "false");

    await blacksmithRow.getByRole("button").focus();
    await expect(blacksmithRow.getByRole("button")).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(blacksmithRow.getByRole("button")).toHaveAttribute("aria-expanded", "false");
    await page.waitForTimeout(650);
  });

  await test.step("low-confidence state dims totals and exposes the truncation warning", async () => {
    responseBody = lowConfidenceFixture;
    responseDelayMs = 0;
    await page.getByRole("button", { name: "Estimate" }).click();

    await expect(page.locator(".low-confidence-banner")).toContainText(
      "Sampled 1.3 days of history. Monthly figures are that sample multiplied by 23.",
    );
    await expect(page.getByText("SAMPLE TRUNCATED", { exact: true })).toBeVisible();
    await expect(page.getByText("×23.0 to reach a month · low confidence", { exact: true })).toBeVisible();
    await expect(page.getByTestId("confidence-bar").first()).toHaveCSS("height", "4px");
    await expect(page.locator(".vendor-row-total").first()).toHaveCSS("color", "rgb(138, 131, 153)");
    await page.waitForTimeout(650);
  });

  await test.step("error state shows no partial ledger and retry remains operable", async () => {
    responseBody = {
      errors: [
        {
          message: "server copy must not leak",
          extensions: { code: "GITHUB_RATE_LIMITED", status: 403 },
        },
      ],
    };
    await page.getByRole("button", { name: "Estimate" }).click();

    await expect(page.getByText("GITHUB_RATE_LIMITED", { exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "No sample was taken, so there is nothing to price" })).toBeVisible();
    await expect(page.getByText("GitHub is rate-limiting this token. Try again in a few minutes.", { exact: true })).toBeVisible();
    await expect(page.getByTestId("empty-confidence-bar")).toBeVisible();
    await expect(page.locator(".vendor-row")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
    await page.waitForTimeout(650);
  });

  await test.step("the same interface reaches the 360px responsive floor without horizontal page scroll", async () => {
    responseBody = standardFixture;
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(page.locator(".vendor-row").first()).toBeVisible();
    await page.setViewportSize({ width: 360, height: 740 });
    const [scrollWidth, clientWidth] = await page.evaluate(() => [
      document.documentElement.scrollWidth,
      document.documentElement.clientWidth,
    ]);
    expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
    await expect(page.getByRole("heading", { name: /burned 69 CI minutes/ })).toBeVisible();
    await page.waitForTimeout(650);
  });
});
