import { test as base, expect } from '@playwright/test';

/**
 * Collects what a user would experience as broken: uncaught errors, console errors and failed requests.
 * Allowed failures: `GET /sync/progress` answering 404, which the API does when no sync runs and the
 * dashboard treats as "idle", and `GET /market/regime` for SP500 or NDX answering 404 until those indexes
 * are onboarded, which hides the regime badge (#149).
 */
const EXPECTED_FAILURES = [/\/sync\/progress/, /\/market\/regime\?index_code=(SP500|NDX)\b/];

export const test = base.extend<{ problems: string[] }>({
  // `provide` is Playwright's fixture callback (usually named `use`, which the react-hooks lint rule mistakes for a hook).
  problems: async ({ page }, provide) => {
    const problems: string[] = [];

    page.on('pageerror', (error) => problems.push(`page error: ${error.message}`));
    page.on('console', (message) => {
      if (message.type() !== 'error') return;
      const url = message.location().url;
      if (EXPECTED_FAILURES.some((pattern) => pattern.test(url))) return;
      problems.push(`console error: ${message.text()} ${url}`.trim());
    });
    page.on('response', (response) => {
      if (response.status() < 400) return;
      if (EXPECTED_FAILURES.some((pattern) => pattern.test(response.url()))) return;
      problems.push(`HTTP ${response.status()}: ${response.url()}`);
    });
    page.on('requestfailed', (request) => {
      if (EXPECTED_FAILURES.some((pattern) => pattern.test(request.url()))) return;
      // Navigations away abort in-flight requests; those are not failures.
      if (request.failure()?.errorText === 'net::ERR_ABORTED') return;
      problems.push(`request failed: ${request.url()} ${request.failure()?.errorText ?? ''}`.trim());
    });

    await provide(problems);
  },
});

export { expect };
