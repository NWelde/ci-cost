import { defineConfig, devices } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = dirname(fileURLToPath(import.meta.url));
const E2E_PORT = process.env.E2E_PORT ?? "4000";
const E2E_BASE_URL = `http://127.0.0.1:${E2E_PORT}`;

// Tests the production path — one process serving both the API and the
// built client, no Vite dev server and no proxy — per plan/07-verification.md.
// Tier A intercepts every /graphql call client-side (see e2e/helpers/mockGraphql.ts),
// so the server never reaches GitHub for those tests; it still needs *some*
// token value to pass its own boot check, hence the fixture fallback.
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: E2E_BASE_URL,
    trace: "on-first-retry",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "desktop",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } },
    },
    {
      name: "mobile",
      use: { ...devices["Desktop Chrome"], viewport: { width: 360, height: 740 } },
    },
  ],
  webServer: {
    command: "node packages/server/dist/index.js",
    cwd: ROOT,
    url: `${E2E_BASE_URL}/healthz`,
    reuseExistingServer: !process.env.CI,
    env: {
      PORT: E2E_PORT,
      WEB_ROOT: join(ROOT, "packages", "web", "dist"),
      GITHUB_TOKEN: process.env.GITHUB_TOKEN ?? process.env.GH_TOKEN ?? "e2e-fixture-token",
    },
  },
});
