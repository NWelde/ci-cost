import type { Page } from "@playwright/test";

// Intercepts /graphql and replies with a frozen fixture body, regardless of
// what the client actually asked for. Tier A tests only care what the UI
// does with a given response shape, never what real usage produced it.
export async function mockGraphqlResponse(page: Page, body: unknown, status = 200): Promise<void> {
  await page.unroute("**/graphql");
  await page.route("**/graphql", async (route) => {
    await route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(body),
    });
  });
}

export async function mockGraphqlError(
  page: Page,
  code: string,
  message: string,
  extensions: Record<string, unknown> = {},
): Promise<void> {
  await mockGraphqlResponse(page, {
    errors: [{ message, extensions: { code, ...extensions } }],
  });
}
