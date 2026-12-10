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
    await page.getByRole('link', { name: 'Journal', exact: true }).click();
    await expect(page).toHaveURL(/\/journal$/);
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

  test('the fundamentals tab filters and sorts on the server and keeps both in the URL', async ({ page, problems }) => {
    await page.goto('/screener');
    await page.getByRole('tab', { name: 'Fundamentals' }).click();
    await expect(page).toHaveURL(/\/screener\?mode=fundamentals$/);
    await expect(page.getByText('Showing 1 to 14 of 14 tickers')).toBeVisible();
    await expect(page.getByTestId('fundamentals-row').first()).toContainText('BBCA');
    await expect(page.getByTestId('fundamentals-stale-count')).toHaveText('1');

    await page.getByLabel('Market cap minimum').fill('100T');
    await page.getByRole('button', { name: 'Apply' }).click();
    await expect(page).toHaveURL(/min_market_cap=100000000000000/);
    await expect(page.getByText('Showing 1 to 6 of 6 tickers')).toBeVisible();

    await page.getByRole('button', { name: 'P/E' }).click();
    await expect(page).toHaveURL(/sort=pe_ratio/);
    await expect(page.getByRole('columnheader', { name: /P\/E/ })).toHaveAttribute('aria-sort', 'descending');
    await expect(page.getByTestId('fundamentals-row').first()).toContainText('BBCA');
    await expect(page.getByTestId('fundamentals-row').last()).toContainText('ASII');

    await page.getByLabel('P/BV minimum').fill('3');
    await page.getByLabel('P/BV maximum').fill('1');
    await page.getByRole('button', { name: 'Apply' }).click();
    await expect(page.getByRole('alert').filter({ hasText: 'P/BV' })).toHaveText(
      'P/BV: the minimum is above the maximum.',
    );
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
    await expect(page.getByText('Experimental').first()).toBeVisible();
    await page.getByRole('button', { name: /Inspect historical edge for BBCA/i }).click();
    await expect(page.getByTestId('screener-audit-row-BBCA')).toBeVisible();
    expect(problems).toEqual([]);
  });

  test('edge gate hides no_edge signals by default and the toggle persists in the URL (#186)', async ({
    page,
    problems,
  }) => {
    await page.goto('/screener');
    await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);

    const toggle = page.getByRole('switch', { name: /Show experimental signals/i });
    await expect(toggle).not.toBeChecked();
    await expect(page.getByTestId('edge-gate')).toContainText(/with no measured edge hidden/);
    await expect(page.locator('[data-edge-status="no_edge"]')).toHaveCount(0);
    await expect(page.locator('[data-edge-status="unproven"]').first()).toBeVisible();

    await toggle.click();
    await expect(page).toHaveURL(/experimental=1/);
    await expect(page.locator('[data-edge-status="no_edge"]').first()).toBeVisible();

    await page.reload();
    await expect(page.getByRole('switch', { name: /Show experimental signals/i })).toBeChecked();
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

  test('trade ticket sizes a position from the last close without placing orders', async ({ page, problems }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/tickers/BBCA');
    await expect(page.locator('canvas').first()).toBeVisible();

    await page.getByRole('button', { name: 'Trade ticket' }).click();
    const ticket = page.getByTestId('trade-ticket');
    await expect(ticket).toBeVisible();
    await expect(ticket.getByTestId('trade-ticket-summary')).toContainText('lots');
    await expect(ticket.getByTestId('trade-ticket-targets')).toContainText('2R');
    await expect(ticket).toContainText('does not place orders');
    expect(problems).toEqual([]);
  });

  test('signal audit loads historical layers, win-rate tabs, and pinned inspector', async ({ page, problems }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/tickers/BBCA?hist=divergence&horizon=20');
    await expect(page.locator('canvas').first()).toBeVisible();
    await expect(page.getByTestId('signal-audit-dock')).toBeVisible();
    await expect(page.getByTestId('signal-audit-dock').getByText('Experimental').first()).toBeVisible();
    await expect(page.getByTestId('signal-audit-dock').getByRole('tab', { name: 'This ticker' })).toBeVisible();
    await expect(page.getByTestId('signal-audit-dock').getByRole('tab', { name: 'Similar setups' })).toBeVisible();

    // Pin an occurrence from the list and confirm inspector + similar setups load cleanly.
    await page.getByTestId('signal-audit-dock').locator('ul button').first().click();
    await expect(page.getByTestId('signal-inspector')).toBeVisible();
    await expect(page.getByTestId('signal-inspector').getByText(/Forward outcomes/i)).toBeVisible();
    expect(problems).toEqual([]);
  });
});

test.describe('trade journal (#191)', () => {
  // The mock API keeps journal writes in memory for the whole run, and tests run in parallel, so this
  // test works on its own ticker (KLBF, which no seeded trade uses) and deletes what it creates.
  test('logs, closes, edits and deletes a trade, with no broker or order step', async ({ page, problems }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/journal?ticker=KLBF');
    await expect(page.getByText('No trades match these filters.')).toBeVisible();
    await expect(page.getByText(/never places orders/)).toBeVisible();

    await page.getByRole('button', { name: 'Log trade' }).click();
    const logForm = page.getByRole('dialog');
    await logForm.getByLabel('Ticker').fill('klbf');
    await logForm.getByLabel('Entry price').fill('1.500');
    await logForm.getByLabel('Quantity (shares)').fill('1000');
    await logForm.getByLabel('Stop').fill('1400');
    await expect(logForm.getByTestId('journal-preview')).toContainText('Open');
    await logForm.getByRole('button', { name: 'Log trade' }).click();
    await expect(logForm).toBeHidden();

    const row = page.getByTestId('journal-row').filter({ hasText: 'KLBF' });
    await expect(row).toHaveCount(1);
    await expect(row.getByText('Open')).toBeVisible();

    await row.getByRole('button', { name: /^Close KLBF/ }).click();
    const closeForm = page.getByRole('dialog');
    await closeForm.getByLabel('Exit price').fill('1700');
    await expect(closeForm.getByTestId('journal-preview')).toContainText(/2[.,]00/);
    await closeForm.getByRole('button', { name: 'Close trade' }).click();
    await expect(closeForm).toBeHidden();
    await expect(row.getByText('Open')).toHaveCount(0);
    await expect(row).toContainText(/2[.,]00/);

    await row.getByRole('button', { name: /^Edit KLBF/ }).click();
    const editForm = page.getByRole('dialog');
    await editForm.getByLabel('Thesis').fill('Rebound from the 1.400 support');
    await editForm.getByRole('button', { name: 'Save changes' }).click();
    await expect(editForm).toBeHidden();
    await expect(row).toContainText('Rebound from the 1.400 support');

    await row.getByRole('button', { name: /^Delete KLBF/ }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: 'Delete' }).click();
    await expect(page.getByText('No trades match these filters.')).toBeVisible();
    expect(problems).toEqual([]);
  });

  test('"Log trade" on a pinned signal opens the journal form prefilled', async ({ page, problems }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/tickers/BBCA?hist=divergence&horizon=20');
    await page.getByTestId('signal-audit-dock').locator('ul button').first().click();
    await page
      .getByTestId('signal-inspector')
      .getByRole('link', { name: /Log trade/ })
      .click();
    await expect(page).toHaveURL(/\/journal$/);
    const form = page.getByRole('dialog');
    await expect(form.getByLabel('Ticker')).toHaveValue('BBCA');
    await expect(form.getByLabel('Signal event')).not.toHaveValue('');
    await page.keyboard.press('Escape');
    await expect(form).toBeHidden();
    expect(problems).toEqual([]);
  });
});

async function installClsObserver(page: import('@playwright/test').Page) {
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
}

async function readCls(page: import('@playwright/test').Page) {
  return page.evaluate(() => (window as unknown as { __stockhubCls: number }).__stockhubCls);
}

test.describe('layout stability & reduced motion', () => {
  test('dashboard, tickers, and screener interactions cause zero layout shift (CLS = 0)', async ({
    page,
    problems,
  }) => {
    await page.setViewportSize(VIEWPORTS.desktop);

    // 1. Dashboard: open and close Settings dialog.
    await page.goto('/');
    await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);
    await page.waitForLoadState('networkidle');
    await installClsObserver(page);
    await page.getByRole('button', { name: 'Settings' }).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);
    expect(await readCls(page)).toBe(0);

    // 2. Tickers: search and clear filter.
    await page.goto('/tickers');
    await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);
    await page.waitForLoadState('networkidle');
    await installClsObserver(page);
    const search = page.getByPlaceholder('Search by symbol or name');
    await search.fill('BBCA');
    await expect(page.getByRole('link', { name: 'BBCA' })).toBeVisible();
    await search.fill('');
    await page.waitForLoadState('networkidle');
    expect(await readCls(page)).toBe(0);

    // 3. Screener: toggle invalidated signals and switch Divergence <-> Triangle modes.
    await page.goto('/screener');
    await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);
    await page.waitForLoadState('networkidle');
    await installClsObserver(page);
    await page.getByRole('switch', { name: 'Include invalidated signals' }).click();
    await page.waitForLoadState('networkidle');
    await page.getByRole('tab', { name: 'Triangle' }).click();
    await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);
    await page.waitForLoadState('networkidle');
    await page.getByRole('tab', { name: 'Divergence' }).click();
    await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);
    await page.waitForLoadState('networkidle');
    expect(await readCls(page)).toBe(0);

    expect(problems).toEqual([]);
  });

  test('prefers-reduced-motion clamps transition and animation durations', async ({ page, problems }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/screener');
    await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);

    const transitionMs = await page.evaluate(() => {
      const el = document.querySelector('[data-slot="tabs-trigger"]');
      if (!el) return -1;
      const dur = getComputedStyle(el).transitionDuration;
      return parseFloat(dur) * (dur.endsWith('ms') ? 1 : 1000);
    });
    expect(transitionMs).toBeGreaterThanOrEqual(0);
    expect(transitionMs).toBeLessThanOrEqual(1);
    expect(problems).toEqual([]);
  });
});
