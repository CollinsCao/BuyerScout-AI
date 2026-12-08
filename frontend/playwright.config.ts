import { defineConfig, devices } from "@playwright/test";

const databaseUrl =
  process.env.BUYERSCOUT_DATABASE_URL ??
  "postgresql+psycopg://buyerscout:buyerscout@127.0.0.1:54334/buyerscout_test";
const webPort = process.env.BUYERSCOUT_WEB_PORT ?? "3000";
const webOrigin = `http://127.0.0.1:${webPort}`;

export default defineConfig({
  testDir: "./tests",
  timeout: 60_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  retries: 0,
  use: {
    baseURL: webOrigin,
    viewport: { width: 1440, height: 900 },
    trace: "retain-on-failure",
  },
  projects: [{ name: "desktop-chrome", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command:
        "cd ../backend && UV_PROJECT_ENVIRONMENT=venv uv run uvicorn app.main:app --host 127.0.0.1 --port 8000",
      url: "http://127.0.0.1:8000/health",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
      env: {
        BUYERSCOUT_DATABASE_URL: databaseUrl,
        BUYERSCOUT_WEB_ORIGIN: webOrigin,
        BUYERSCOUT_LIVE_MODE: "false",
        BUYERSCOUT_DEMO_MODE: "true",
        BUYERSCOUT_DISABLE_ENV_FILE: "1",
      },
    },
    {
      command: `npm run start -- --hostname 127.0.0.1 --port ${webPort}`,
      url: webOrigin,
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
  ],
});
