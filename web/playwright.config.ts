import { defineConfig } from "@playwright/test";

const PORT = process.env.CLAIMCV_E2E_PORT ?? "8757";

export default defineConfig({
  testDir: "e2e",
  workers: 1, // the tests share one demo database
  timeout: 20_000,
  use: { actionTimeout: 5_000, baseURL: `http://localhost:${PORT}`, locale: "en-US", launchOptions: { executablePath: process.env.CHROME_PATH || undefined } },
  webServer: {
    command: `${process.env.CLAIMCV_PYTHON ?? "python"} -m claimcv serve --demo --no-browser --port ${PORT}`,
    url: `http://localhost:${PORT}/api/state`,
    reuseExistingServer: false,
  },
});
