import { expect, test } from "@playwright/test";

// Hits the real server and real GitHub. Assert invariants and relationships,
// never specific dollar figures or minute counts — the sampled window moves
// hour to hour. Skipped entirely without a token so a fork's CI doesn't fail
// on a missing secret. Every test title carries the literal "@live" tag so
// `playwright test --grep @live` / `--grep-invert @live` (see package.json's
// test:e2e / test:e2e:live) can select this file alone.
test.skip(!process.env.GITHUB_TOKEN && !process.env.GH_TOKEN, "GITHUB_TOKEN/GH_TOKEN not set");

// vitejs/vite (the plan's original multi-class target) uses an "ubuntu-slim"
// runner label the classifier doesn't recognize — it fails loudly by design
// (see scripts/crossvalidate.ts's comment), so it can't stand as a live
// target either. actions/checkout gives the same Linux+macOS+Windows spread.
const MULTI_CLASS_REPO = "actions/checkout";
const PRIMARY_REPO = "nwelde/ci-cost";
// Public, zero Actions runs ever — see the crossvalidate.ts exploration notes.
const NO_RUNS_REPO = "NWelde/NWelde";

test.describe("health and schema @live", () => {
  test("GET /healthz returns 200 with status ok", async ({ request: req }) => {
    const response = await req.get("/healthz");
    expect(response.status()).toBe(200);
    expect(await response.json()).toEqual({ status: "ok" });
  });

  test("catalogVersion and vendors resolve without touching GitHub", async ({ request: req }) => {
    const response = await req.post("/graphql", {
      data: { query: "{ catalogVersion vendors { id } }" },
    });
    const body = await response.json();
    expect(typeof body.data.catalogVersion).toBe("string");
    expect(body.data.vendors.length).toBeGreaterThan(0);
  });
});

test.describe(`live estimate against ${PRIMARY_REPO} @live`, () => {
  test("renders a result within 60s with sane invariants, no console/network errors", async ({ page }) => {
    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    const failedRequests: string[] = [];
    page.on("requestfailed", (req) => failedRequests.push(req.url()));

    await page.goto("/");
    await page.getByPlaceholder("owner/repo").fill(PRIMARY_REPO);
    await page.getByRole("button", { name: "Estimate" }).click();

    await expect(page.getByRole("heading", { name: `Estimate for ${PRIMARY_REPO}` })).toBeVisible({
      timeout: 60_000,
    });

    const vendorsResponse = await page.request.post("/graphql", {
      data: { query: "{ vendors { id } }" },
    });
    const { data: vendorsData } = await vendorsResponse.json();

    const rows = page.locator(".vendor-row");
    await expect(rows).toHaveCount(vendorsData.vendors.length);

    const totals = await page.locator(".vendor-row-total").allTextContents();
    expect(totals.length).toBeGreaterThan(0);
    const numericTotals = totals.map(Number);
    for (const total of numericTotals) {
      expect(Number.isFinite(total)).toBe(true);
      expect(total).toBeGreaterThanOrEqual(0);
    }
    for (let i = 1; i < numericTotals.length; i++) {
      expect(numericTotals[i]).toBeGreaterThanOrEqual(numericTotals[i - 1]!);
    }

    const summaryText = await page.locator(".measured-summary").innerText();
    expect(summaryText).toMatch(/\d/);

    expect(consoleErrors).toEqual([]);
    expect(failedRequests).toEqual([]);
  });

  test("the client does not recompute: every displayed total equals the API's totalMonthlyCost", async ({
    page,
  }) => {
    await page.goto("/");
    await page.getByPlaceholder("owner/repo").fill(PRIMARY_REPO);
    await page.getByRole("button", { name: "Estimate" }).click();
    await expect(page.getByRole("heading", { name: `Estimate for ${PRIMARY_REPO}` })).toBeVisible({
      timeout: 60_000,
    });

    const apiResponse = await page.request.post("/graphql", {
      data: {
        query:
          "query($repo: String!, $windowDays: Int!) { estimate(repo: $repo, windowDays: $windowDays) { vendors { vendor totalMonthlyCost } } }",
        variables: { repo: PRIMARY_REPO, windowDays: 30 },
      },
    });
    const { data } = await apiResponse.json();
    const apiTotalsByVendor = new Map(
      data.estimate.vendors.map((v: { vendor: string; totalMonthlyCost: number }) => [v.vendor, v.totalMonthlyCost]),
    );

    const rows = page.locator(".vendor-row");
    const count = await rows.count();
    for (let i = 0; i < count; i++) {
      const row = rows.nth(i);
      const vendorName = await row.locator("button .font-display").innerText();
      const displayedTotal = Number(await row.locator(".vendor-row-total").innerText());
      expect(displayedTotal).toBe(apiTotalsByVendor.get(vendorName));
    }
  });
});

test.describe(`multi-class coverage against ${MULTI_CLASS_REPO} @live`, () => {
  test("at least two runner classes appear, and at least one vendor is not like-for-like", async ({ page }) => {
    await page.goto("/");
    await page.getByPlaceholder("owner/repo").fill(MULTI_CLASS_REPO);
    await page.getByRole("button", { name: "Estimate" }).click();
    await expect(page.getByRole("heading", { name: `Estimate for ${MULTI_CLASS_REPO}` })).toBeVisible({
      timeout: 60_000,
    });

    const apiResponse = await page.request.post("/graphql", {
      data: {
        query:
          "query($repo: String!, $windowDays: Int!) { estimate(repo: $repo, windowDays: $windowDays) { vendors { vendor isLikeForLike } } }",
        variables: { repo: MULTI_CLASS_REPO, windowDays: 30 },
      },
    });
    const { data } = await apiResponse.json();
    const notLikeForLike = data.estimate.vendors.find((v: { isLikeForLike: boolean }) => !v.isLikeForLike);
    expect(notLikeForLike).toBeTruthy();

    const row = page.locator(".vendor-row").filter({ hasText: notLikeForLike.vendor });
    await row.getByRole("button").first().click();
    await expect(row.getByText("min/mo it can't run")).toBeVisible();

    // github-actions is always is_like_for_like (it's the current vendor —
    // build_comparison.py/compare.ts price it against its own catalog entry,
    // which by construction covers every class the sampler can emit), so its
    // expanded line items are the full runner-class breakdown for this repo.
    const fullRow = page.locator(".vendor-row").filter({ hasText: "github-actions" });
    await fullRow.getByRole("button").first().click();
    const runnerClasses = new Set(await fullRow.locator("tbody tr td:first-child").allTextContents());
    expect(runnerClasses.size).toBeGreaterThanOrEqual(2);
  });
});

test.describe("no-runs repo @live", () => {
  test(`${NO_RUNS_REPO} renders the NO_RUNS copy, not an empty ledger`, async ({ page }) => {
    await page.goto("/");
    await page.getByPlaceholder("owner/repo").fill(NO_RUNS_REPO);
    await page.getByRole("button", { name: "Estimate" }).click();

    await expect(
      page.getByText("No Actions runs in the last 30 days. Try a longer window, or a repo that runs CI."),
    ).toBeVisible({ timeout: 30_000 });
    await expect(page.locator(".vendor-row")).toHaveCount(0);
  });
});
