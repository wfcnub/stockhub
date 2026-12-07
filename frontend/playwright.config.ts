import { defineConfig, devices } from '@playwright/test';

const APP_PORT = 3100;
const BASE_URL = `http://127.0.0.1:${APP_PORT}`;

/**
 * Smoke and accessibility tests against a production build and the mock API (e2e/mock-api).
 * Build first with `npm run e2e:build`; `npm run e2e` then starts both servers (scripts/serve.mjs).
 */
export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: BASE_URL,
    // No animations: stable screenshots, and axe does not read colours halfway through a fade.
    reducedMotion: 'reduce',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `node scripts/serve.mjs --app-port ${APP_PORT}`,
    url: BASE_URL,
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
