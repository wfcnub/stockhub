import AxeBuilder from '@axe-core/playwright';
import { expect, test } from './fixtures';
import { PAGES, THEMES, VIEWPORTS, openPage } from './pages';

type Violation = Awaited<ReturnType<AxeBuilder['analyze']>>['violations'][number];

const BLOCKING_IMPACTS = ['serious', 'critical'];

function describeViolation(violation: Violation): string {
  const targets = violation.nodes
    .slice(0, 3)
    .map((node) => node.target.join(' '))
    .join('; ');
  return `${violation.id} (${violation.impact}): ${violation.help}. ${violation.nodes.length} element(s), e.g. ${targets}`;
}

for (const [viewportName, viewport] of Object.entries(VIEWPORTS)) {
  for (const theme of THEMES) {
    test.describe(`axe, ${viewportName}, ${theme}`, () => {
      test.use({ viewport, colorScheme: theme });

      for (const appPage of PAGES) {
        test(`${appPage.path} has no serious or critical violations`, async ({ page }) => {
          await openPage(page, appPage, theme);
          await page.waitForLoadState('networkidle');

          const results = await new AxeBuilder({ page })
            .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
            .analyze();

          const blocking = results.violations.filter((violation) => BLOCKING_IMPACTS.includes(violation.impact ?? ''));
          expect(blocking.map(describeViolation)).toEqual([]);
        });
      }
    });
  }
}
