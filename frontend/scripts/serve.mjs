/**
 * Serves a built frontend against the mock API, for Playwright and the screenshot script.
 *
 *   node scripts/serve.mjs [--dir <frontend dir>] [--app-port 3100] [--api-port 4010]
 *
 * The app must be built for same-origin mode first (`npm run e2e:build`, which sets
 * NEXT_PUBLIC_API_URL=/api/v1); it then reaches the mock API through its own /api proxy
 * (BACKEND_INTERNAL_URL). `--dir` lets you serve another checkout, for example a build of `master`
 * for the "before" screenshots, with this script from your branch. A mock API that already answers on
 * the API port is reused. Stops both processes on SIGINT or SIGTERM.
 */
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const { values } = parseArgs({
  options: {
    dir: { type: 'string', default: process.cwd() },
    'app-port': { type: 'string', default: '3100' },
    'api-port': { type: 'string', default: '4010' },
  },
});

const here = dirname(fileURLToPath(import.meta.url));
const appDir = resolve(values.dir);
const appPort = values['app-port'];
const apiPort = values['api-port'];
const apiUrl = `http://127.0.0.1:${apiPort}/api/v1/stats`;
const nextBin = resolve(appDir, 'node_modules/next/dist/bin/next');

function fail(message) {
  console.error(`serve: ${message}`);
  process.exit(1);
}

if (!existsSync(nextBin)) fail(`no node_modules in ${appDir}; run npm ci there first`);
if (!existsSync(resolve(appDir, '.next/BUILD_ID'))) fail(`no build in ${appDir}; run npm run e2e:build there first`);

async function isUp(url) {
  try {
    return (await fetch(url)).ok;
  } catch {
    return false;
  }
}

const children = [];
function start(command, args, env) {
  const child = spawn(command, args, { cwd: appDir, env: { ...process.env, ...env }, stdio: 'inherit' });
  children.push(child);
  child.on('exit', (code) => {
    if (!stopping) fail(`${args[0]} exited with code ${code}`);
  });
}

let stopping = false;
function stop() {
  stopping = true;
  for (const child of children) child.kill('SIGTERM');
  process.exit(0);
}
process.on('SIGINT', stop);
process.on('SIGTERM', stop);

if (!(await isUp(apiUrl))) {
  start(process.execPath, [resolve(here, '../e2e/mock-api/server.mjs')], { PORT: apiPort });
}
start(process.execPath, [nextBin, 'start', '-H', '127.0.0.1', '-p', appPort], {
  BACKEND_INTERNAL_URL: `http://127.0.0.1:${apiPort}`,
});
