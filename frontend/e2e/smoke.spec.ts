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

test.describe('market filters (#148)', () => {
  test('exchange and asset class filters narrow the list and live in the URL', async ({ page, problems }) => {
    await page.goto('/tickers');
    await expect(page.getByRole('link', { name: 'BBCA' })).toBeVisible();

    await page.getByRole('combobox', { name: 'Exchange' }).click();
    await page.getByRole('option', { name: 'NASDAQ', exact: true }).click();
    await expect(page).toHaveURL(/exchange=NASDAQ/);
    await expect(page.getByRole('link', { name: 'AAPL' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'BBCA' })).toHaveCount(0);

    await page.getByRole('combobox', { name: 'Asset class' }).click();
    await page.getByRole('option', { name: 'ETFs' }).click();
    await expect(page).toHaveURL(/asset_class=etf/);
    await expect(page.getByText('No tickers match these filters.')).toBeVisible();

    await page.getByRole('button', { name: 'Clear filters' }).click();
    await expect(page).toHaveURL(/\/tickers$/);
    await expect(page.getByRole('link', { name: 'BBCA' })).toBeVisible();
    expect(problems).toEqual([]);
  });

  test('the screener market bar narrows every tab and non-IDX rows link by EXCHANGE:SYMBOL', async ({
    page,
    problems,
  }) => {
    await page.goto('/screener');
    await expect(page.getByRole('link', { name: 'BBCA' })).toBeVisible();

    await page.getByRole('combobox', { name: 'Exchange' }).click();
    await page.getByRole('option', { name: 'NASDAQ', exact: true }).click();
    await expect(page).toHaveURL(/exchange=NASDAQ/);
    // One exchange: the min traded value is typed in its currency, with presets for it.
    await expect(page.getByText('20-day median daily traded value in USD', { exact: false })).toBeVisible();
    await expect(page.getByRole('button', { name: '10M' })).toBeVisible();
    const aapl = page.getByRole('link', { name: 'AAPL' });
    await expect(aapl).toBeVisible();
    await expect(aapl).toHaveAttribute('href', '/tickers/NASDAQ%3AAAPL?mode=divergence');
    await expect(page.getByText('US$ 12,40 B')).toBeVisible();
    // Amounts in IDR through /fx/rates; native again afterwards so later steps see US$ amounts.
    await page.getByRole('radio', { name: 'IDR' }).click();
    await expect(page.getByText('≈ Rp 203,36 T')).toBeVisible();
    await expect(page.getByText(/converted at daily closes of 09 Dec 2026/)).toBeVisible();
    await page.getByRole('radio', { name: 'Native' }).click();
    await expect(page.getByText('US$ 12,40 B')).toBeVisible();
    await expect(page.getByRole('link', { name: 'BBCA' })).toHaveCount(0);

    await page.getByRole('tab', { name: 'Fundamentals' }).click();
    await expect(page).toHaveURL(/mode=fundamentals&exchange=NASDAQ/);
    await expect(page.getByTestId('fundamentals-row')).toHaveCount(1);
    await expect(page.getByText('US$ 3,40 T')).toBeVisible();

    await page.getByRole('button', { name: 'Any market' }).click();
    await expect(page).toHaveURL(/\/screener\?mode=fundamentals$/);
    await expect(page.getByRole('link', { name: 'BBCA' })).toBeVisible();
    expect(problems).toEqual([]);
  });

  test('an unknown exchange in the URL is ignored', async ({ page }) => {
    await page.goto('/tickers?exchange=LSE');
    await expect(page.getByRole('link', { name: 'BBCA' })).toBeVisible();
    await expect(page).toHaveURL(/\/tickers$/);
  });
});

test.describe('navigation', () => {
  test('the sidebar links open the main pages on desktop', async ({ page }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/');
    await page.getByRole('link', { name: 'Tickers', exact: true }).click();
    await expect(page).toHaveURL(/\/tickers$/);
    await page.getByRole('link', { name: 'Screener', exact: true }).click();
    await expect(page).toHaveURL(/\/screener$/);
    await page.getByRole('link', { name: 'Confluence', exact: true }).click();
    await expect(page).toHaveURL(/\/confluence$/);
    await page.getByRole('link', { name: 'Versions', exact: true }).click();
    await expect(page).toHaveURL(/\/detectors\/compare$/);
    await page.getByRole('link', { name: 'Watchlists', exact: true }).click();
    await expect(page).toHaveURL(/\/watchlists$/);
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

test.describe('confluence (#220, #341)', () => {
  test('ranks tickers by agreement count and freshness, shows Ranking not validated and keeps filters in the URL', async ({
    page,
    problems,
  }) => {
    await page.goto('/confluence');
    await expect(page.getByRole('note', { name: 'Ranking aid, not a trade recommendation' })).toBeVisible();
    await expect(page.getByTestId('confluence-not-validated')).toHaveText('Ranking not validated');
    await expect(page.getByRole('columnheader', { name: 'Agreement' })).toBeVisible();
    await expect(page.getByRole('columnheader', { name: 'Freshness' })).toBeVisible();
    await expect(page.getByRole('columnheader', { name: 'Score' })).toHaveCount(0);
    await expect(page.getByRole('columnheader', { name: '20-day median traded value' })).toBeVisible();
    const rows = page.getByTestId('confluence-row');
    await expect(rows).toHaveCount(3);
    await expect(rows.first().getByRole('link', { name: 'BBCA' })).toBeVisible();
    await expect(rows.first().getByTestId('confluence-agreement')).toHaveText('2');
    await expect(rows.first().getByTestId('confluence-freshness')).toHaveText('0%');
    await expect(rows.first().getByTestId('confluence-freshness-note')).toContainText('Freshness 0:');
    await expect(page.getByTestId('confluence-no-proven-edge-notice')).toBeVisible();
    await expect(page.getByTestId('confluence-missing').first()).toContainText('ROE, P/BV');
    await expect(page.getByTestId('confluence-low-sample')).toHaveCount(1);

    await page.getByRole('switch', { name: 'Include experimental signals (unvalidated)' }).click();
    await expect(page).toHaveURL(/include_experimental=true/);
    await expect(rows).toHaveCount(4);
    await expect(rows.last().getByRole('link', { name: 'GOTO' })).toBeVisible();
    await expect(rows.last().getByTestId('confluence-agreement')).toHaveText('0');
    await expect(rows.last().getByTestId('confluence-no-proven-signal')).toHaveText('no proven signal');

    await page.getByRole('radio', { name: 'Bearish' }).click();
    await expect(page).toHaveURL(/direction=bearish/);
    await expect(rows).toHaveCount(1);
    await expect(rows.first().getByTestId('confluence-freshness')).toHaveText('85%');
    await expect(rows.first().locator('[data-edge-status="edge"]')).toBeVisible();
    await expect(rows.first().locator('[data-edge-status="edge"]')).toContainText('Loses less than random');
    await expect(rows.first().locator('[data-edge-status="edge"]')).toHaveAttribute('data-rating-tone', 'neutral');
    await expect(rows.first().getByTestId('stock-avg-move')).toHaveText('stock avg +2.20%');
    await expect(rows.first().getByTestId('confluence-freshness-note')).toHaveCount(0);
    await expect(page.getByTestId('confluence-no-proven-edge-notice')).toHaveCount(0);

    await page.goto('/confluence?min_traded_value=1000000000000');
    await expect(rows).toHaveCount(1);
    await expect(rows.first().getByRole('link', { name: 'BBCA' })).toBeVisible();
    expect(problems).toEqual([]);
  });
});

test.describe('market-wide moves (#354)', () => {
  test('flags the rows, and groups them only on request without changing their rank', async ({ page, problems }) => {
    await page.goto('/confluence');
    const rows = page.getByTestId('confluence-row');
    await expect(rows).toHaveCount(3);
    await expect(page.getByTestId('confluence-market-wide')).toHaveText([
      'Part of a market-wide move (57 stocks)',
      'Part of a market-wide move (57 stocks)',
    ]);
    await expect(page.getByTestId('confluence-move-group')).toHaveCount(0);

    await page.getByRole('switch', { name: 'Group market-wide moves' }).click();
    await expect(page).toHaveURL(/group=market_wide/);
    await expect(page.getByTestId('confluence-move-group')).toContainText('57 stocks in the market, 2 listed here');
    await expect(page.getByTestId('confluence-other-rows')).toHaveText('Not part of a market-wide move');
    await expect(rows.locator('td:first-child')).toHaveText(['1', '2', '3']);
    expect(problems).toEqual([]);
  });
});

test.describe('live detector leaderboard (#154)', () => {
  test('ranks detectors by live expectancy, notes the ones below zero and keeps the window in the URL', async ({
    page,
    problems,
  }) => {
    await page.goto('/detectors/live');
    await expect(page.getByRole('heading', { name: '4 detectors · 68 live trades in 90 days' })).toBeVisible();
    await expect(page.getByTestId('shadow-row')).toHaveCount(4);
    await expect(page.getByTestId('shadow-below-zero-note')).toContainText('Triangle');
    await expect(page.locator('[data-testid="shadow-row"][data-status="below_zero"]')).toContainText(
      'Below zero (live)',
    );
    await expect(page.getByTestId('shadow-sparkline')).toHaveCount(2);
    // Detection lag (#304): triangle has 38 of 70 live signals gone before entry.
    await expect(page.getByTestId('shadow-late-note')).toContainText('Triangle');
    await expect(page.locator('[data-testid="shadow-detection-lag"][data-late="true"]')).toContainText(
      '54% gone before entry',
    );

    await page.getByRole('combobox', { name: 'Rolling window' }).click();
    await page.getByRole('option', { name: '180 days' }).click();
    await expect(page).toHaveURL(/\/detectors\/live\?window=180$/);
    await expect(page.getByRole('heading', { name: /live trades in 180 days$/ })).toBeVisible();
    expect(problems).toEqual([]);
  });
});

test.describe('detector version compare (#188)', () => {
  test('compares divergence 1.0.0 with 1.1.0 per horizon and keeps the pick in the URL', async ({ page, problems }) => {
    await page.goto('/detectors/compare');
    await expect(page.getByRole('heading', { name: 'Bullish RSI divergence: 1.0.0 vs 1.1.0' })).toBeVisible();
    await expect(page.getByRole('region', { name: /trading days$/ })).toHaveCount(4);
    const h20 = page.getByRole('region', { name: '+20 trading days' });
    await expect(h20.locator('[data-verdict="b_better"]')).toBeVisible();
    await expect(h20.getByRole('row', { name: /Win rate/ })).toContainText('+7.0 pp');
    const h60 = page.getByRole('region', { name: '+60 trading days' });
    await expect(h60.locator('[data-verdict="low_sample"]')).toBeVisible();
    await expect(h60.getByText('Low sample')).toBeVisible();

    await page.getByRole('button', { name: 'Swap versions A and B' }).click();
    await expect(page).toHaveURL(/detector=divergence&a=1\.1\.0&b=1\.0\.0/);
    await expect(page.getByRole('heading', { name: 'Bullish RSI divergence: 1.1.0 vs 1.0.0' })).toBeVisible();
    await expect(h20.locator('[data-verdict="a_better"]')).toBeVisible();

    // Triangle has one version: the page says so instead of showing an empty table.
    await page.goto('/detectors/compare?detector=triangle');
    await expect(page.getByText('Nothing to compare', { exact: true })).toBeVisible();
    await expect(page.getByRole('region', { name: /trading days$/ })).toHaveCount(0);
    expect(problems.filter((problem) => !/signals\/compare\?detector_id=triangle/.test(problem))).toEqual([]);
  });
});

test.describe('data health (#193)', () => {
  test('the dashboard card shows the worst status, check samples and narrows by index', async ({ page, problems }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/');
    const card = page.getByRole('region', { name: 'Data health' });
    const checks = card.getByRole('list', { name: 'Data checks' });
    await expect(checks.getByTestId('data-health-check')).toHaveCount(6);
    await expect(checks.getByTestId('data-health-check').first()).toContainText('Stale prices');
    await expect(checks.getByTestId('data-health-check').nth(1)).toContainText('Missed syncs');
    // sync_missed samples are index codes: shown as text, never as a /tickers link.
    await expect(checks.getByTestId('data-health-check').nth(2)).toContainText('Scheduled jobs');
    await expect(checks.getByRole('link', { name: 'LQ45' })).toHaveCount(0);
    await expect(card.locator('[data-health-status="warn"]').first()).toHaveText('Warning');
    await expect(checks.getByRole('link', { name: 'GOTO' })).toHaveAttribute('href', '/tickers/GOTO');

    await card.getByRole('combobox', { name: 'Index' }).click();
    await page.getByRole('option', { name: 'LQ45' }).click();
    await expect(checks.getByRole('link', { name: 'GOTO' })).toHaveCount(0);
    await expect(checks.getByRole('link', { name: 'SMGR' })).toBeVisible();
    expect(problems).toEqual([]);
  });
});

test.describe('scheduled jobs on the data-health card (#360)', () => {
  for (const [name, viewport] of Object.entries(VIEWPORTS)) {
    test(`${name}: each job shows its result in words, inside the card`, async ({ page, problems }) => {
      await page.setViewportSize(viewport);
      await page.goto('/');
      const jobs = page.getByRole('list', { name: 'Scheduled jobs' });
      const row = (label: string) => jobs.getByTestId('data-health-job').filter({ hasText: `${label}:` });
      await expect(jobs.getByTestId('data-health-job')).toHaveCount(11);
      await expect(row('Backup')).toContainText('ok');
      await expect(row('Backup')).toContainText('10 Dec 2026, 00:41 WIB');
      await expect(row('US sync')).toContainText('missed');
      await expect(row('Singapore sync')).toContainText('timed out');
      await expect(row('Malaysia sync')).toContainText('killed');
      await expect(row('Data jobs')).toContainText('skipped, low disk');
      await expect(row('Restore test')).toContainText('unknown');
      await expect(row('Disk space')).toContainText('low');
      expect(await jobs.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
      expect(problems).toEqual([]);
    });
  }

  test('a backend without job data shows the card as before', async ({ page, problems }) => {
    await page.route(/\/health\/data/, async (route) => {
      const response = await route.fetch();
      const body = await response.json();
      body.checks = body.checks.filter((check: { id: string }) => check.id !== 'jobs');
      await route.fulfill({ response, json: body });
    });
    await page.goto('/');
    await expect(page.getByTestId('data-health-check')).toHaveCount(5);
    await expect(page.getByText('Scheduled jobs')).toHaveCount(0);
    expect(problems).toEqual([]);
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
    // "Log as paper trade" carries the row's signal and the panel horizon to the journal (#305)
    await expect(page.getByTestId('log-paper-trade-BBCA')).toHaveAttribute('href', /paper=1.*horizon=20/);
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
  test('EXCHANGE:SYMBOL routes open a non-IDX ticker in its own currency (#147)', async ({ page, problems }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    // Encoded the way the app links it, and pasted with a bare colon: both resolve to NASDAQ:AAPL.
    for (const path of ['/tickers/NASDAQ%3AAAPL', '/tickers/nasdaq:aapl']) {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 2, name: 'AAPL' })).toBeVisible();
      await expect(page.getByText('NASDAQ · USD')).toBeVisible();
      await expect(page.getByText('Market cap (USD)')).toBeVisible();
      await expect(page.getByText('US$ 3,40 T')).toBeVisible();
    }

    // An IDX ticker keeps its bare URL and rupiah formatting.
    await page.goto('/tickers?search=BBCA');
    await page.getByRole('link', { name: 'BBCA', exact: true }).click();
    await expect(page).toHaveURL(/\/tickers\/BBCA$/);
    await expect(page.getByText('IDX · IDR')).toBeVisible();
    await expect(page.getByText('Rp 1.120,00 T')).toBeVisible();
    expect(problems).toEqual([]);
  });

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

  test('regime badge and dividend/split markers (#149)', async ({ page, problems }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    // BBCA's home index in the mock is LQ45, so the badge falls back to JCI, the IDX broad index.
    await page.goto('/tickers/BBCA');
    await expect(page.locator('canvas').first()).toBeVisible();
    const badge = page.getByTestId('regime-badge');
    await expect(badge).toHaveAttribute('data-regime', 'bull');
    await expect(badge).toContainText('JCI · Bull');
    await expect(badge).toContainText(/since \d{2} \w{3} \d{4}/);

    await page.getByRole('button', { name: /Overlays/i }).click();
    await page.getByRole('switch', { name: 'Dividends and splits' }).click();
    await page.keyboard.press('Escape');
    await expect(page).toHaveURL(/events=1/);
    await expect(page.getByRole('list', { name: 'Chart legend' })).toContainText('D Ex-dividend');
    await page.waitForLoadState('networkidle');

    // A US ticker uses SP500, which the mock (like production today) has not onboarded: no badge, no error.
    await page.goto('/tickers/NASDAQ%3AAAPL?events=1');
    await expect(page.getByRole('heading', { level: 2, name: 'AAPL' })).toBeVisible();
    await expect(page.getByRole('list', { name: 'Chart legend' })).toContainText('S Split');
    await page.waitForLoadState('networkidle');
    await expect(badge).toHaveCount(0);
    expect(problems).toEqual([]);
  });

  test('earnings and central bank markers with the source credit (#283)', async ({ page, problems }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/tickers/BBCA');
    await expect(page.locator('canvas').first()).toBeVisible();
    await page.getByRole('button', { name: /Overlays/i }).click();
    await page.getByRole('switch', { name: 'Earnings and central bank meetings' }).click();
    await page.keyboard.press('Escape');
    await expect(page).toHaveURL(/cal=1/);
    const legend = page.getByRole('list', { name: 'Chart legend' });
    await expect(legend).toContainText('E Earnings');
    await expect(legend).toContainText('F FOMC · J BoJ policy · B BI board');
    const credit = page.getByTestId('calendar-credit');
    await expect(credit.getByRole('link', { name: 'Bank of Japan' })).toHaveAttribute('href', /boj\.or\.jp/);
    await expect(page.getByTestId('calendar-upcoming')).toContainText('Earnings (scheduled)');
    await expect(page.getByTestId('calendar-upcoming')).toContainText('BI board decision');
    await page.waitForLoadState('networkidle');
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
    await page.getByTestId('signal-audit-occurrences').locator('button').first().click();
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

  test('"Log as paper trade" on a pinned signal opens the journal form prefilled', async ({ page, problems }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/tickers/BBCA?hist=divergence&horizon=20');
    await page.getByTestId('signal-audit-occurrences').locator('button').first().click();
    await page
      .getByTestId('signal-inspector')
      .getByRole('link', { name: /Log as paper trade/ })
      .click();
    await expect(page).toHaveURL(/\/journal$/);
    const form = page.getByRole('dialog', { name: 'Log a paper trade' });
    await expect(form.getByLabel('Ticker')).toHaveValue('BBCA');
    await expect(form.getByLabel('Thesis')).toHaveValue(/^Paper trade, no real money\./);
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

test.describe('watchlists', () => {
  // The mock API keeps watchlists in memory for the whole run, so each test makes its own uniquely named
  // list and deletes it, leaving the seeded "Core banks" list as it was.
  test('create a list, add and remove tickers, rename and delete it', async ({ page, problems }) => {
    const name = `E2E ${Date.now()}`;
    await page.goto('/watchlists');
    await page.getByRole('button', { name: 'New watchlist' }).first().click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('Name').fill(name);
    await dialog.getByRole('button', { name: 'Create' }).click();
    await expect(page).toHaveURL(/\?list=\d+$/);
    await expect(page.getByTestId('watchlist-detail').getByText(name)).toBeVisible();
    await expect(page.getByText('No tickers yet.')).toBeVisible();

    const symbolInput = page.getByLabel('Ticker symbol to add');
    await symbolInput.fill('adro');
    await page.getByRole('button', { name: 'Add', exact: true }).click();
    const table = page.getByTestId('watchlist-table');
    await expect(table.getByRole('link', { name: /^ADRO/ })).toBeVisible();

    await symbolInput.fill('ADRO');
    await page.getByRole('button', { name: 'Add', exact: true }).click();
    await expect(page.getByRole('alert').filter({ hasText: `ADRO is already on watchlist '${name}'` })).toBeVisible();

    await table.getByRole('button', { name: 'Remove ADRO' }).click();
    await expect(page.getByText('No tickers yet.')).toBeVisible();

    await page.getByRole('button', { name: 'Rename' }).click();
    await page.getByRole('dialog').getByLabel('Name').fill(`${name} renamed`);
    await page.getByRole('dialog').getByRole('button', { name: 'Rename' }).click();
    await expect(page.getByTestId('watchlist-detail').getByText(`${name} renamed`)).toBeVisible();

    await page.getByRole('button', { name: 'Delete', exact: true }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: 'Delete' }).click();
    await expect(page.getByRole('list', { name: 'Watchlists' }).getByText(`${name} renamed`)).toHaveCount(0);
    await expect(page.getByTestId('watchlist-detail').getByText('Core banks')).toBeVisible();
    // The duplicate add above is meant to answer 409 (and the browser logs it); nothing else may fail.
    const expectedConflict = /\b409\b.*\/api\/v1\/watchlists\/\d+\/items$/;
    expect(problems.filter((problem) => !expectedConflict.test(problem))).toEqual([]);
  });

  test('a ticker page adds its symbol to a new list from the popover', async ({ page }) => {
    const name = `From ticker ${Date.now()}`;
    await page.goto('/tickers/ADRO');
    await page.getByRole('button', { name: 'Add to watchlist' }).click();
    const popover = page.getByTestId('add-to-watchlist');
    await popover.getByLabel('New watchlist name').fill(name);
    await popover.getByRole('button', { name: 'Create' }).click();
    await expect(popover.getByText(`ADRO added to ${name}.`)).toBeVisible();

    await popover.getByRole('link', { name: 'Open watchlists' }).click();
    await page.getByRole('list', { name: 'Watchlists' }).getByText(name).click();
    await expect(page.getByTestId('watchlist-table').getByRole('link', { name: /^ADRO/ })).toBeVisible();

    await page.getByRole('button', { name: 'Delete', exact: true }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: 'Delete' }).click();
    await expect(page.getByRole('list', { name: 'Watchlists' }).getByText(name)).toHaveCount(0);
  });
});

test.describe('strategy lab (#153)', () => {
  test('runs an audit and shows the required caveats, realised drawdown and edge status', async ({
    page,
    problems,
  }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/lab');
    const rule = page.getByRole('group', { name: 'Rule 1' });
    await expect(rule.getByRole('combobox', { name: 'Direction' })).toHaveText('Bullish only');
    await expect(page.getByRole('combobox', { name: 'Universe' })).toHaveText('JCI');

    await page.getByRole('button', { name: 'Run audit' }).click();
    const results = page.getByTestId('lab-results');
    await expect(results.getByTestId('lab-disclaimer')).toContainText('Historical, in-sample, not validated.');
    await expect(results.getByTestId('lab-drawdown')).toContainText('Realised drawdown (understates intra-trade)');
    await expect(results.getByTestId('lab-benchmark')).toContainText('JCI buy and hold');
    await expect(results.getByTestId('lab-benchmark-line')).toBeVisible();
    await expect(results.getByTestId('lab-rule-row')).toHaveAttribute('data-edge', 'no_edge');
    await expect(results.getByTestId('lab-no-edge-note')).toBeVisible();
    await expect(results.getByTestId('lab-capacity-note')).toBeVisible();
    await expect(results.getByRole('region', { name: 'Latest taken trades' })).toContainText('BBCA');
    await expect(results.getByTestId('lab-split')).toHaveCount(0);
    expect(problems).toEqual([]);
  });

  test('shows the dev and test halves side by side with the split on (#289)', async ({ page, problems }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto('/lab');
    await page.getByRole('switch', { name: 'Dev/test split' }).click();
    await page.getByRole('button', { name: 'Run audit' }).click();
    const split = page.getByTestId('lab-split');
    await expect(split.getByTestId('lab-split-dev')).toContainText('dev (in-sample)');
    await expect(split.getByTestId('lab-split-dev')).toContainText('+18.40%');
    await expect(split.getByTestId('lab-split-test')).toContainText('test (held out)');
    await expect(split.getByTestId('lab-split-test')).toContainText('+1.20%');
    const dev = await split.getByTestId('lab-split-dev').boundingBox();
    const test = await split.getByTestId('lab-split-test').boundingBox();
    expect(dev && test && Math.abs(dev.y - test.y) < 2 && test.x > dev.x).toBe(true);
    expect(problems).toEqual([]);
  });
});
