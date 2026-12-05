import { defineConfig } from "@playwright/test";

// The end-to-end check of plan step 7. It needs the backend, a worker and the dashboard already running;
// see e2e/dashboard.spec.ts for the settings.
export default defineConfig({
  testDir: "e2e",
  timeout: 300_000,
  expect: { timeout: 30_000 },
  workers: 1,
  reporter: [["list"]],
  outputDir: "../outputs/step7/playwright",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    viewport: { width: 1440, height: 900 },
    screenshot: "only-on-failure",
  },
});
