/**
 * Takes the same screenshots every time, for before/after comparisons in a PR.
 *
 *   node scripts/screenshots.mjs --out <dir> [--base-url http://127.0.0.1:3100]
 *        [--pages home,tickers,ticker,screener] [--themes dark,light] [--widths 1440,390] [--full-page]
 *
 * Output names are `<page>-<theme>-<width>.png`. It needs a running app on the mock API:
 * `npm run e2e:serve` (after `npm run e2e:build`). For the "before" set, build the base branch in its own
 * worktree and serve it on another port with this checkout's script:
 *
 *   git worktree add /tmp/before origin/master && (cd /tmp/before/frontend && npm ci && npm run e2e:build)
 *   node scripts/serve.mjs --dir /tmp/before/frontend --app-port 3101 &    # starts the mock API too
 *   node scripts/screenshots.mjs --base-url http://127.0.0.1:3101 --out shots/before
 *
 * The mock data is synthetic, so screenshots show layout and colour, never real prices.
 */
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { chromium } from '@playwright/test';

const PAGES = {
  home: '/',
  tickers: '/tickers',
  ticker: '/tickers/BBCA',
  screener: '/screener',
  'screener-triangle': '/screener?mode=triangle',
  'screener-fundamentals': '/screener?mode=fundamentals',
  confluence: '/confluence',
  'confluence-market-wide': '/confluence?group=market_wide',
};
const DEFAULT_PAGES = ['home', 'tickers', 'ticker', 'screener'];
const HEIGHTS = { 390: 844 };

const { values } = parseArgs({
  options: {
    out: { type: 'string' },
    'base-url': { type: 'string', default: 'http://127.0.0.1:3100' },
    pages: { type: 'string', default: DEFAULT_PAGES.join(',') },
    themes: { type: 'string', default: 'dark,light' },
    widths: { type: 'string', default: '1440,390' },
    'full-page': { type: 'boolean', default: false },
  },
});

if (!values.out) {
  console.error('screenshots: --out <dir> is required');
  process.exit(1);
}

const outDir = resolve(values.out);
const baseUrl = values['base-url'].replace(/\/+$/, '');
const pages = values.pages.split(',');
const themes = values.themes.split(',');
const widths = values.widths.split(',').map(Number);

for (const name of pages) {
  if (!(name in PAGES)) {
    console.error(`screenshots: unknown page "${name}"; use ${Object.keys(PAGES).join(', ')}`);
    process.exit(1);
  }
}

mkdirSync(outDir, { recursive: true });
const browser = await chromium.launch();

try {
  for (const theme of themes) {
    for (const width of widths) {
      const context = await browser.newContext({
        viewport: { width, height: HEIGHTS[width] ?? 900 },
        colorScheme: theme === 'light' ? 'light' : 'dark',
        reducedMotion: 'reduce',
      });
      await context.addInitScript((value) => window.localStorage.setItem('stockhub-theme', value), theme);

      for (const name of pages) {
        const page = await context.newPage();
        await page.goto(`${baseUrl}${PAGES[name]}`);
        // Data first (no loading skeletons), then the chart canvases, then a short settle.
        await page
          .locator('[data-slot="skeleton"]')
          .first()
          .waitFor({ state: 'detached', timeout: 15_000 })
          .catch(() => {});
        if (name === 'ticker') await page.locator('canvas').first().waitFor({ timeout: 15_000 });
        await page.waitForLoadState('networkidle');
        await page.waitForTimeout(800);

        const file = resolve(outDir, `${name}-${theme}-${width}.png`);
        await page.screenshot({ path: file, fullPage: values['full-page'] });
        console.log(file);
        await page.close();
      }
      await context.close();
    }
  }
} finally {
  await browser.close();
}
