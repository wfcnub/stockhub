import { expect, test } from './fixtures';
import { PAGES, THEMES, VIEWPORTS, openPage } from './pages';

for (const [viewportName, viewport] of Object.entries(VIEWPORTS)) {
  for (const theme of THEMES) {
    test.describe(`${viewportName}, ${theme}`, () => {
      test.use({ viewport, colorScheme: theme });

      for (const appPage of PAGES) {
        test(`${appPage.path} loads its data without errors`, async ({ page, problems }) => {
          await openPage(page, appPage, theme);
          // Let late requests and chart rendering settle before judging the console.
          await page.waitForLoadState('networkidle');
          expect(problems).toEqual([]);
        });
      }
    });
  }
}

test.describe('navigation', () => {
  test('the sidebar links open the main pages on desktop', async ({ page }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/');
    await page.getByRole('link', { name: 'Tickers', exact: true }).click();
    await expect(page).toHaveURL(/\/tickers$/);
    await page.getByRole('link', { name: 'Screener', exact: true }).click();
    await expect(page).toHaveURL(/\/screener$/);
    await page.getByRole('link', { name: 'Dashboard', exact: true }).click();
    await expect(page).toHaveURL(/\/$/);
  });

  test('the sidebar opens as a sheet on mobile', async ({ page }) => {
    await page.setViewportSize(VIEWPORTS.mobile);
    await page.goto('/');
    await page.getByRole('button', { name: 'Toggle Sidebar' }).click();
    const sheet = page.getByRole('dialog');
    await expect(sheet.getByRole('link', { name: 'Screener' })).toBeVisible();
    await sheet.getByRole('link', { name: 'Screener' }).click();
    await expect(page).toHaveURL(/\/screener$/);
  });

  test('a ticker row opens its chart page', async ({ page }) => {
    await page.goto('/tickers');
    await page.getByRole('link', { name: 'BBCA' }).click();
    await expect(page).toHaveURL(/\/tickers\/BBCA$/);
    await expect(page.getByText('Rp 1.120,00 T')).toBeVisible();
  });
});

test.describe('theme', () => {
  test('the toggle switches between dark and light', async ({ page }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/');
    const html = page.locator('html');
    await expect(html).toHaveClass(/dark/);
    await page.getByRole('button', { name: 'Switch to light theme' }).click();
    await expect(html).not.toHaveClass(/dark/);
    await page.getByRole('button', { name: 'Switch to dark theme' }).click();
    await expect(html).toHaveClass(/dark/);
  });
});

test.describe('screener', () => {
  test('the triangle tab shows triangle results and keeps its mode in the URL', async ({ page, problems }) => {
    await page.goto('/screener');
    await page.getByRole('tab', { name: 'Triangle' }).click();
    await expect(page.getByRole('tab', { name: 'Triangle', selected: true })).toBeVisible();
    await expect(page.getByRole('columnheader', { name: 'Confidence' })).toBeVisible();
    await expect(page).toHaveURL(/mode=triangle/);
    await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);
    expect(problems).toEqual([]);
  });

  test('a filter reaches the URL and narrows the table', async ({ page }) => {
    await page.goto('/screener?mode=triangle&tri_dir=bullish');
    await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);
    await expect(page.getByText('Bearish', { exact: true })).toHaveCount(0);
    await expect(page.getByText('Bullish', { exact: true }).first()).toBeVisible();
  });

  test('lowering pivot left to 3 caps confirmed max to 2 and still returns results', async ({ page, problems }) => {
    await page.goto('/screener');
    await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);

    const pivotLeft = page.getByLabel('Pivot left');
    const confirmedMax = page.getByLabel('Confirmed max');
    await pivotLeft.fill('3');

    await expect(confirmedMax).toHaveValue('2');
    await expect(page).toHaveURL(/pivot_left=3/);
    await expect(page).toHaveURL(/conf_max=2/);
    await expect(page.getByText('Failed to load signals')).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'BBCA' })).toBeVisible();
    expect(problems).toEqual([]);
  });

  test('liquidity filter filters both screeners and persists in URL', async ({ page, problems }) => {
    await page.goto('/screener');
    await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);

    const liquidityInput = page.getByLabel('Min traded value (20d)');
    await liquidityInput.fill('5500000000');

    await expect(page).toHaveURL(/min_traded_value=5500000000/);
    await expect(page.getByText('Failed to load signals')).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'BBCA' })).toBeVisible();

    await page.getByRole('tab', { name: 'Triangle' }).click();
    await expect(page).toHaveURL(/mode=triangle/);
    await expect(page).toHaveURL(/min_traded_value=5500000000/);
    await expect(page.getByLabel('Min traded value (20d)')).toHaveValue('5500000000');
    await expect(page.getByText('Failed to load signals')).toHaveCount(0);
    expect(problems).toEqual([]);
  });
});

test.describe('ticker chart', () => {
  test('compact toolbar popovers, audit panel and ?mode aliases work and persist in URL', async ({
    page,
    problems,
  }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/tickers/BBCA?mode=triangle');
    await expect(page.locator('canvas').first()).toBeVisible();

    // Legacy ?mode=triangle activates the Triangle overlay on first load.
    await page.getByRole('button', { name: /Overlays/i }).click();
    await expect(page.getByRole('switch', { name: 'Triangle patterns' })).toBeChecked();
    await page.getByRole('switch', { name: 'Bullish RSI divergence' }).click();
    await expect(page).toHaveURL(/overlays=divergence(%2C|,)triangle/);
    await page.keyboard.press('Escape');

    // Indicators popover toggles RSI and MACD settings.
    await page.getByRole('button', { name: /Indicators/i }).click();
    await expect(page.getByRole('switch', { name: 'RSI 14 pane' })).toBeChecked();
    await page.getByRole('radio', { name: 'ema' }).click();
    await expect(page).toHaveURL(/macd=ema/);
    await page.keyboard.press('Escape');

    // Audit panel toggles historical layers and horizon in URL.
    await page.getByRole('button', { name: /Audit/i }).click();
    const auditDock = page.getByTestId('signal-audit-dock');
    await expect(auditDock).toBeVisible();
    await auditDock.getByRole('switch', { name: 'Triangle patterns' }).click();
    await expect(page).toHaveURL(/hist=triangle/);
    await auditDock.getByRole('radio', { name: '+60d' }).click();
    await expect(page).toHaveURL(/horizon=60/);

    await page.waitForLoadState('networkidle');
    expect(problems).toEqual([]);
  });

  test('?mode=divergence opens with Bullish RSI divergence overlay and RSI pane active', async ({ page, problems }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/tickers/BBCA?mode=divergence');
    await expect(page.locator('canvas').first()).toBeVisible();

    await page.getByRole('button', { name: /Overlays/i }).click();
    await expect(page.getByRole('switch', { name: 'Bullish RSI divergence' })).toBeChecked();
    await expect(page.getByRole('switch', { name: 'Triangle patterns' })).not.toBeChecked();
    await page.keyboard.press('Escape');

    await page.getByRole('button', { name: /Indicators/i }).click();
    await expect(page.getByRole('switch', { name: 'RSI 14 pane' })).toBeChecked();
    await page.keyboard.press('Escape');

    await page.waitForLoadState('networkidle');
    expect(problems).toEqual([]);
  });

  test('toggling range, indicators, overlays, and audit panel causes zero layout shift (CLS = 0)', async ({
    page,
    problems,
  }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/tickers/BBCA');
    await expect(page.locator('canvas').first()).toBeVisible();
    await page.waitForLoadState('networkidle');

    const initialRect = await page.getByTestId('chart-hud').boundingBox();
    expect(initialRect).not.toBeNull();

    // Install a Web Vitals LayoutShift observer.
    await page.evaluate(() => {
      const win = window as unknown as { __stockhubCls: number };
      win.__stockhubCls = 0;
      const observer = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          const shift = entry as PerformanceEntry & { value?: number; hadRecentInput?: boolean };
          if (!shift.hadRecentInput) {
            win.__stockhubCls += shift.value ?? 0;
          }
        }
      });
      observer.observe({ type: 'layout-shift', buffered: false });
    });

    await page.getByRole('radio', { name: '1Y' }).click();
    await page.waitForLoadState('networkidle');

    await page.getByRole('button', { name: /Indicators/i }).click();
    await page.getByRole('button', { name: 'MA 200' }).click();
    await page.getByRole('switch', { name: 'RSI 14 pane' }).click();
    await page.keyboard.press('Escape');

    await page.getByRole('button', { name: /Overlays/i }).click();
    await page.getByRole('switch', { name: 'Bullish RSI divergence' }).click();
    await page.getByRole('switch', { name: 'Triangle patterns' }).click();
    await page.keyboard.press('Escape');

    await page.getByRole('button', { name: /Audit/i }).click();
    await expect(page.getByTestId('signal-audit-dock')).toBeVisible();
    await page.getByRole('button', { name: 'Close Signal Audit panel' }).click();

    await page.waitForLoadState('networkidle');
    const finalRect = await page.getByTestId('chart-hud').boundingBox();
    expect(finalRect?.y).toBe(initialRect?.y);
    expect(finalRect?.height).toBe(initialRect?.height);
    const cls = await page.evaluate(() => (window as unknown as { __stockhubCls: number }).__stockhubCls);
    expect(cls).toBe(0);
    expect(problems).toEqual([]);
  });
});
