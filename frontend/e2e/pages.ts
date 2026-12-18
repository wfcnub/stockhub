import { expect } from '@playwright/test';
import type { Page } from '@playwright/test';

export type Theme = 'dark' | 'light';

export interface AppPage {
  name: string;
  path: string;
  /** Resolves when the page shows its data, not only its loading state. */
  ready: (page: Page) => Promise<void>;
}

export const THEMES: Theme[] = ['dark', 'light'];

export const VIEWPORTS = {
  desktop: { width: 1440, height: 900 },
  mobile: { width: 390, height: 844 },
} as const;

async function noSkeletons(page: Page) {
  await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);
}

export const PAGES: AppPage[] = [
  {
    name: 'home',
    path: '/',
    ready: async (page) => {
      await expect(page.getByRole('heading', { name: 'Charts and signal screens for listed stocks' })).toBeVisible();
      await expect(page.getByText('Jakarta Composite Index').first()).toBeVisible();
      await noSkeletons(page);
    },
  },
  {
    name: 'tickers',
    path: '/tickers',
    ready: async (page) => {
      await expect(page.getByRole('link', { name: 'BBCA' })).toBeVisible();
      await expect(page.getByText('15 symbols')).toBeVisible();
      await noSkeletons(page);
    },
  },
  {
    name: 'ticker',
    path: '/tickers/BBCA',
    ready: async (page) => {
      await expect(page.getByRole('heading', { name: 'BBCA', exact: true }).first()).toBeVisible();
      await expect(page.getByText('Rp 1.120,00 T')).toBeVisible();
      await expect(page.locator('canvas').first()).toBeVisible();
      await noSkeletons(page);
    },
  },
  {
    name: 'screener',
    path: '/screener',
    ready: async (page) => {
      await expect(page.getByRole('tab', { name: 'Divergence', selected: true })).toBeVisible();
      await expect(page.getByRole('link', { name: 'BBCA' })).toBeVisible();
      await noSkeletons(page);
    },
  },
  {
    name: 'screener-fundamentals',
    path: '/screener?mode=fundamentals',
    ready: async (page) => {
      await expect(page.getByRole('tab', { name: 'Fundamentals', selected: true })).toBeVisible();
      await expect(page.getByRole('link', { name: 'BBCA' })).toBeVisible();
      await expect(page.getByRole('list', { name: 'Coverage by field' })).toBeVisible();
      await noSkeletons(page);
    },
  },
  {
    name: 'confluence',
    path: '/confluence',
    ready: async (page) => {
      await expect(page.getByRole('note', { name: 'Ranking aid, not a trade recommendation' })).toBeVisible();
      await expect(page.getByTestId('confluence-row').first()).toBeVisible();
      await noSkeletons(page);
    },
  },
  {
    name: 'confluence-market-wide',
    path: '/confluence?group=market_wide',
    ready: async (page) => {
      await expect(page.getByTestId('confluence-move-group')).toBeVisible();
      await noSkeletons(page);
    },
  },
  {
    name: 'live-leaderboard',
    path: '/detectors/live',
    ready: async (page) => {
      await expect(page.getByRole('heading', { name: /^4 detectors · / })).toBeVisible();
      await noSkeletons(page);
    },
  },
  {
    name: 'detector-compare',
    path: '/detectors/compare',
    ready: async (page) => {
      await expect(page.getByRole('heading', { name: 'Bullish RSI divergence: 1.0.0 vs 1.1.0' })).toBeVisible();
      await noSkeletons(page);
    },
  },
  {
    name: 'watchlists',
    path: '/watchlists',
    ready: async (page) => {
      // The mock API seeds one list, "Core banks", with BBCA, BBRI and TLKM.
      await expect(page.getByTestId('watchlist-table').getByRole('link', { name: /^BBCA/ })).toBeVisible();
      await noSkeletons(page);
    },
  },
  {
    name: 'journal',
    path: '/journal',
    ready: async (page) => {
      await expect(page.getByRole('heading', { name: 'Trade journal' })).toBeVisible();
      await expect(page.getByTestId('journal-row').filter({ hasText: 'BBCA' })).toBeVisible();
      await expect(page.getByText('Closed trades', { exact: true })).toBeVisible();
      await noSkeletons(page);
    },
  },
  {
    name: 'lab',
    path: '/lab',
    ready: async (page) => {
      await expect(page.getByRole('heading', { name: 'Strategy lab' })).toBeVisible();
      await expect(page.getByRole('group', { name: 'Rule 1' })).toBeVisible();
      await noSkeletons(page);
    },
  },
];

/** Opens a page in a theme (next-themes reads the stored choice) and waits for its data. */
export async function openPage(page: Page, appPage: AppPage, theme: Theme) {
  await page.addInitScript((value) => window.localStorage.setItem('stockhub-theme', value), theme);
  await page.goto(appPage.path);
  await expect(page.locator('html')).toHaveClass(theme === 'dark' ? /(^|\s)dark(\s|$)/ : /^((?!dark).)*$/);
  await appPage.ready(page);
}
