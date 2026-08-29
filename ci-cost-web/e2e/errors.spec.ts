import { expect, test } from "@playwright/test";
import { mockGraphqlError } from "./helpers/mockGraphql.js";

// Copy mirrors errorCopy.ts, which mirrors plan/03-graphql-api.md's table.
// NO_RUNS is deliberately absent: App.tsx branches it into its own "no_runs"
// state (a plain sentence, no retry button), not the generic error path
// these tests exercise.
const ERROR_CASES: { code: string; serverMessage: string; expectedCopy: string; extensions?: Record<string, unknown> }[] = [
  {
    code: "INVALID_REPO",
    serverMessage: "Enter a repository as owner/repo.",
    expectedCopy: "Enter a repository as owner/repo.",
  },
  {
    code: "INVALID_WINDOW",
    serverMessage: "Choose a window between 1 and 90 days.",
    expectedCopy: "Choose a window between 1 and 90 days.",
  },
  {
    code: "GITHUB_NOT_FOUND",
    serverMessage: "No repository by that name, or this deployment's token can't see it.",
    expectedCopy: "No repository by that name, or this deployment's token can't see it.",
  },
  {
    code: "GITHUB_RATE_LIMITED",
    serverMessage: "GitHub is rate-limiting this token. Try again in a few minutes.",
    expectedCopy: "GitHub is rate-limiting this token. Try again in a few minutes.",
  },
  {
    code: "GITHUB_ERROR",
    serverMessage: "GitHub said something went sideways",
    extensions: { status: 502 },
    expectedCopy: "GitHub returned an error (HTTP 502).",
  },
  {
    code: "UNRECOGNIZED_RUNNER_LABEL",
    serverMessage: "This repo uses a runner label ci-cost doesn't know: gpu-xl.",
    extensions: { labels: ["gpu-xl"] },
    expectedCopy: "This repo uses a runner label ci-cost doesn't know: gpu-xl.",
  },
  {
    code: "UNMAPPED_RUNNER_CLASS",
    serverMessage: '"depot" has no entry for gpu-xl, so it can\'t be priced against this repo.',
    extensions: { vendor: "depot", runnerClasses: ["gpu-xl"] },
    expectedCopy: '"depot" has no entry for gpu-xl, so it can\'t be priced against this repo.',
  },
  {
    code: "INTERNAL",
    serverMessage: "boom",
    expectedCopy: "Something went wrong.",
  },
];

for (const { code, serverMessage, expectedCopy, extensions } of ERROR_CASES) {
  test(`${code} renders the table copy and a working Try again button`, async ({ page }) => {
    await mockGraphqlError(page, code, serverMessage, extensions);
    await page.goto("/");
    await page.getByPlaceholder("owner/repo").fill("owner/repo");
    await page.getByRole("button", { name: "Estimate" }).click();

    await expect(page.getByText(expectedCopy, { exact: true })).toBeVisible();
    const retry = page.getByRole("button", { name: "Try again" });
    await expect(retry).toBeVisible();

    await mockGraphqlError(page, code, serverMessage, extensions);
    await retry.click();
    await expect(page.getByText(expectedCopy, { exact: true })).toBeVisible();
  });
}

test("NO_RUNS renders the no-runs sentence, not a generic error", async ({ page }) => {
  await mockGraphqlError(page, "NO_RUNS", "No Actions runs in the last 30 days. Nothing to price.");
  await page.goto("/");
  await page.getByPlaceholder("owner/repo").fill("owner/repo");
  await page.getByRole("button", { name: "Estimate" }).click();

  await expect(
    page.getByText("No Actions runs in the last 30 days. Try a longer window, or a repo that runs CI."),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
});

test("the client branches on extensions.code, never on message text", async ({ page }) => {
  await mockGraphqlError(page, "INVALID_REPO", "asdf jkl; this is not real copy");
  await page.goto("/");
  await page.getByPlaceholder("owner/repo").fill("owner/repo");
  await page.getByRole("button", { name: "Estimate" }).click();

  await expect(page.getByText("Enter a repository as owner/repo.", { exact: true })).toBeVisible();
  await expect(page.getByText("asdf jkl; this is not real copy")).toHaveCount(0);
});

test("an unknown code falls back to the INTERNAL copy rather than rendering blank", async ({ page }) => {
  await mockGraphqlError(page, "SOME_FUTURE_CODE", "a code the client has never seen");
  await page.goto("/");
  await page.getByPlaceholder("owner/repo").fill("owner/repo");
  await page.getByRole("button", { name: "Estimate" }).click();

  await expect(page.getByText("Something went wrong.", { exact: true })).toBeVisible();
});
