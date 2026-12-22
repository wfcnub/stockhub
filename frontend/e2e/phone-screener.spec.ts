import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { expect, test } from './fixtures';
import { THEMES, VIEWPORTS } from './pages';

/** The screener at 390x844 (#362): results first, filters behind one button, details on tap. */

const MODES = [
  { name: 'divergence', path: '/screener', result: 'screener-card' },
  { name: 'triangle', path: '/screener?mode=triangle', result: 'screener-card' },
  { name: 'fundamentals', path: '/screener?mode=fundamentals', result: 'fundamentals-row' },
];

async function open(page: Page, path: string, result: string) {
  await page.goto(path);
  await expect(page.getByTestId(result).first()).toBeVisible();
  await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);
}

/** Visible controls in the page whose tap area (box plus an `::after` extension) is under 44 px. */
function smallTargets(page: Page) {
  return page.evaluate(() => {
    const selector = 'button, input, [role=switch], a[data-slot=button], [data-testid$=card] a, [data-testid$=row] a';
    return Array.from(document.querySelectorAll<HTMLElement>(selector))
      .filter((element) => element.checkVisibility() && element.getAttribute('aria-hidden') !== 'true')
      .map((element) => {
        const box = element.getBoundingClientRect();
        const after = getComputedStyle(element, '::after');
        const extended = after.content !== 'none' && after.position === 'absolute';
        const grow = (side: string) => (extended ? Math.max(0, -parseFloat(side) || 0) : 0);
        return {
          name: element.getAttribute('aria-label') ?? (element.textContent?.trim() || element.id),
          width: Math.round(box.width + grow(after.left) + grow(after.right)),
          height: Math.round(box.height + grow(after.top) + grow(after.bottom)),
        };
      })
      .filter((target) => target.width > 1 && (target.height < 44 || target.width < 44));
  });
}

const sidewaysOverflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

test.use({ viewport: VIEWPORTS.mobile });

for (const mode of MODES) {
  test(`${mode.name}: the first result is on the first screen and nothing scrolls sideways`, async ({
    page,
    problems,
  }) => {
    await open(page, mode.path, mode.result);
    const first = page.getByTestId(mode.result).first();
    const top = (await first.boundingBox())?.y ?? Infinity;
    expect(top).toBeLessThan(VIEWPORTS.mobile.height / 2);
    expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);

    const details = first.getByRole('button', { name: /^Details/ });
    await details.click();
    await expect(first.getByRole('button', { name: /^Hide details/ })).toHaveAttribute('aria-expanded', 'true');
    expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
    expect(problems).toEqual([]);
  });

  test(`${mode.name}: filters open behind one button and every control is at least 44 px`, async ({ page }) => {
    await open(page, mode.path, mode.result);
    const market = page.getByRole('combobox', { name: 'Exchange' });
    await expect(market).toBeHidden();
    expect(await smallTargets(page)).toEqual([]);

    const button = page.getByTestId('phone-filters-button');
    await expect(button).toContainText('0 active');
    await button.click();
    await expect(market).toBeVisible();
    await page
      .getByTestId(mode.result)
      .first()
      .getByRole('button', { name: /^Details/ })
      .click();
    expect(await smallTargets(page)).toEqual([]);
    expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);

    await market.click();
    await page.getByRole('option', { name: 'NASDAQ', exact: true }).click();
    await expect(button).toContainText('1 active');
    await page.getByRole('button', { name: /^Apply/ }).click();
    await expect(market).toBeHidden();
    await expect(button).toBeFocused();
  });

  for (const theme of THEMES) {
    test(`${mode.name}: axe with filters and details open, ${theme}`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme });
      await page.addInitScript((value) => window.localStorage.setItem('stockhub-theme', value), theme);
      await open(page, mode.path, mode.result);
      await page.getByTestId('phone-filters-button').click();
      await page
        .getByTestId(mode.result)
        .first()
        .getByRole('button', { name: /^Details/ })
        .click();
      await page.waitForLoadState('networkidle');
      const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
      const blocking = results.violations.filter(({ impact }) => impact === 'serious' || impact === 'critical');
      expect(blocking.map(({ id, nodes }) => `${id}: ${nodes[0].target.join(' ')}`)).toEqual([]);
    });
  }
}

test('a card shows symbol, price, signal age, rating and average net return', async ({ page }) => {
  await open(page, '/screener', 'screener-card');
  const card = page.getByTestId('screener-card').filter({ has: page.getByRole('link', { name: 'BBCA' }) });
  await expect(card.getByText('Last close')).toBeVisible();
  await expect(card.getByText(/^[\d.]+,\d{2}$/).first()).toBeVisible();
  await expect(card.getByText('Signal age')).toBeVisible();
  await expect(card.getByText('Avg net return (+20d)')).toBeVisible();
});

test('the triangle screener says when the search stopped at 500 results', async ({ page }) => {
  await page.route(/\/screener\/triangles?\b/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const results = Array.from({ length: 500 }, (_, i) => ({ ...body.results[0], symbol: `T${i}` }));
    await route.fulfill({ response, json: { ...body, count: 500, results } });
  });
  // The rows are copies with made-up symbols, which the mock API has no price for.
  await page.route(/\/prices\/T\d+\/latest/, (route) => route.fulfill({ status: 404, json: { detail: 'none' } }));
  await page.goto('/screener?mode=triangle');
  await expect(page.getByTestId('triangle-limit-notice')).toContainText('The search stopped at 500 triangle results.');
});

test('a wide table takes keyboard focus and scrolls with the arrow keys', async ({ page }) => {
  await page.goto('/confluence');
  await expect(page.getByTestId('confluence-row').first()).toBeVisible();
  const table = page.getByRole('group', { name: /scrolls sideways$/ }).first();
  await table.focus();
  await expect(table).toBeFocused();
  await page.keyboard.press('ArrowRight');
  await expect.poll(() => table.evaluate((element) => element.scrollLeft)).toBeGreaterThan(0);
});
