# Browser tests and screenshots

Playwright runs against a production build of the frontend and a mock API with synthetic data (`mock-api/server.mjs`: 15 IDX tickers, 420 daily bars, a few divergences and triangles, fundamentals for 14 tickers with some fields missing and one stale, a confluence ranking (bullish rows with no proven edge, two of them in one market-wide move, and one bearish row with edge), divergence stats for versions 1.0.0 and 1.1.0 (triangle has one version), a trade journal seeded with four trades, and a fixed strategy lab audit result for any valid `POST /lab/audit`; not real prices). Watchlists (seeded with a "Core banks" list of BBCA, BBRI and TLKM) and journal trades are kept in memory until the mock restarts, so a spec that writes makes its own uniquely named list or uses its own ticker, and deletes what it creates. The app reaches the mock through its own `/api` proxy, the same way it reaches the backend in the container image.

## Run the tests

```bash
cd frontend
npx playwright install chromium   # once per machine
npm run e2e:build                 # production build with NEXT_PUBLIC_API_URL=/api/v1
npm run e2e                       # starts the mock API and the app, then runs the specs
```

| Spec                     | Checks                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `smoke.spec.ts`          | each page loads its data, with no page errors, console errors or failed requests, in light and dark at 1440 and 390 wide; navigation, theme toggle, the mobile sidebar sheet, the screener's triangle and fundamentals tabs and filters, the market filters on /tickers and /screener (the mock lists AAPL on NASDAQ only when `exchange` asks for it), the confluence ranking, its filters and its market-wide move grouping, the detector version compare page, the live leaderboard and its window picker, the chart views (with the regime badge and dividend/split markers), the journal's log, close, edit and delete flow, the strategy lab's audit run (caveats, realised drawdown, per-rule edge status) |
| `a11y.spec.ts`           | axe (WCAG 2 A and AA) finds no serious or critical violation on each page, in light and dark at both widths                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `phone-screener.spec.ts` | the screener at 390x844 in all three modes (#362): first result on the first screen, no sideways page scroll, filters behind one button with a count, 44 px touch targets, details on tap, axe with filters and details open; the 500-row note; keyboard scrolling of a wide table                                                                                                                                                                                                                                                                                                                                                                                                                                |

The only HTTP errors the smoke test accepts are `GET /sync/progress` answering 404, which the API does when no sync is running, and `GET /market/regime` for SP500 or NDX answering 404 until those indexes are onboarded. A real regression in any other call fails the test.

`npm run e2e` runs in CI as "Frontend (Playwright smoke and axe)"; on failure the report and traces are attached to the run as `playwright-report`.

## Take before/after screenshots

The same pages, themes and widths every time: `home`, `tickers`, `ticker` (`/tickers/BBCA`), `screener`, `journal`, each in dark and light at 1440 and 390 wide. Names are `<page>-<theme>-<width>.png`. Add `--pages screener-triangle` or `--pages screener-fundamentals` for the other tabs, `--full-page` for the whole page.

```bash
# After: this branch
npm run e2e:build
npm run e2e:serve &                                  # app on 3100, mock API on 4010
npm run screenshots -- --out shots/after

# Before: the base branch, in its own worktree, served on another port
git worktree add /tmp/before origin/master
(cd /tmp/before/frontend && npm ci && npm run e2e:build)
node scripts/serve.mjs --dir /tmp/before/frontend --app-port 3101 &   # reuses the running mock API
npm run screenshots -- --base-url http://127.0.0.1:3101 --out shots/before
```

Stop the servers when you are done (`kill %1 %2`). The base branch needs `e2e:build` to mean the same thing: if it lacks that script, build it with `NEXT_PUBLIC_API_URL=/api/v1 npm run build`.
