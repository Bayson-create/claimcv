import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  workers: 1, // the tests share one demo database
  timeout: 20_000,
  use: { actionTimeout: 5_000, baseURL: "http://localhost:8757", locale: "en-US", launchOptions: { executablePath: process.env.CHROME_PATH || undefined } },
  webServer: {
    command: `${process.env.CLAIMCV_PYTHON ?? "python"} -m claimcv serve --demo --no-browser --port 8757`,
    url: "http://localhost:8757/api/state",
    reuseExistingServer: false,
  },
});
