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
});

test.describe('ticker chart', () => {
  test('the divergence and triangle views switch without errors', async ({ page, problems }) => {
    await page.goto('/tickers/BBCA');
    await expect(page.locator('canvas').first()).toBeVisible();
    await page.getByRole('radio', { name: 'Bullish divergence' }).click();
    await expect(page.getByRole('radio', { name: 'Bullish divergence' })).toBeChecked();
    await page.getByRole('radio', { name: 'Triangle patterns' }).click();
    await expect(page.getByRole('radio', { name: 'Triangle patterns' })).toBeChecked();
    await page.waitForLoadState('networkidle');
    expect(problems).toEqual([]);
  });

  test('?mode=triangle opens the chart on Triangle patterns', async ({ page, problems }) => {
    await page.goto('/tickers/BBCA?mode=triangle');
    await expect(page.locator('canvas').first()).toBeVisible();
    await expect(page.getByRole('radio', { name: 'Triangle patterns' })).toBeChecked();
    await expect(page.getByRole('heading', { name: 'Triangle patterns' })).toBeVisible();
    await page.waitForLoadState('networkidle');
    expect(problems).toEqual([]);
  });

  test('?mode=divergence opens the chart on Bullish divergence', async ({ page, problems }) => {
    await page.goto('/tickers/BBCA?mode=divergence');
    await expect(page.locator('canvas').first()).toBeVisible();
    await expect(page.getByRole('radio', { name: 'Bullish divergence' })).toBeChecked();
    await expect(page.getByRole('heading', { name: 'Price and RSI divergences' })).toBeVisible();
    await page.waitForLoadState('networkidle');
    expect(problems).toEqual([]);
  });
});
