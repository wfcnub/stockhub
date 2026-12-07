/**
 * Generates src/types/api.gen.ts from the backend's OpenAPI schema, or checks that it is up to date.
 *
 *   node scripts/api-types.mjs gen   [--input <openapi.json>]   write src/types/api.gen.ts
 *   node scripts/api-types.mjs check [--input <openapi.json>]   fail when the file differs from the schema
 *
 * Input, first match: --input; the backend's committed ../backend/openapi.json (when it exists); else the
 * schema is exported from the backend app with `uv run python scripts/export_openapi.py`.
 * `npm run check` runs the check first. The check
 * regenerates in memory and never writes, so a stale file fails it with the first differing lines.
 * `npm run types:gen` and `npm run types:check` call this script.
 */
import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import openapiTS, { astToString } from 'openapi-typescript';

const here = dirname(fileURLToPath(import.meta.url));
const frontendDir = resolve(here, '..');
const backendDir = resolve(frontendDir, '../backend');
const outputFile = resolve(frontendDir, 'src/types/api.gen.ts');

const HEADER = `/**
 * Generated from the backend OpenAPI schema by scripts/api-types.mjs. Do not edit by hand:
 * run \`npm run types:gen\` after a backend API change, and \`npm run types:check\` to verify.
 */

`;

const { positionals, values } = parseArgs({
  allowPositionals: true,
  options: { input: { type: 'string' } },
});
const command = positionals[0];

if (command !== 'gen' && command !== 'check') {
  console.error('usage: node scripts/api-types.mjs <gen|check> [--input <openapi.json>]');
  process.exit(2);
}

function loadSchema() {
  if (values.input) return JSON.parse(readFileSync(resolve(values.input), 'utf8'));

  const committed = resolve(backendDir, 'openapi.json');
  if (existsSync(committed)) return JSON.parse(readFileSync(committed, 'utf8'));

  const exported = spawnSync('uv', ['run', 'python', 'scripts/export_openapi.py'], {
    cwd: backendDir,
    encoding: 'utf8',
    maxBuffer: 64 * 1024 * 1024,
  });
  if (exported.status !== 0) {
    console.error(
      `could not export the schema from the backend (needs uv and the backend environment):\n${exported.stderr}`,
    );
    process.exit(1);
  }
  return JSON.parse(exported.stdout);
}

const generated = HEADER + astToString(await openapiTS(loadSchema()));

if (command === 'gen') {
  writeFileSync(outputFile, generated);
  console.log(`wrote ${outputFile}`);
} else {
  const current = existsSync(outputFile) ? readFileSync(outputFile, 'utf8') : '';
  if (current === generated) {
    console.log('src/types/api.gen.ts is up to date');
  } else {
    const a = current.split('\n');
    const b = generated.split('\n');
    const line = a.findIndex((text, i) => text !== b[i]);
    const at = line === -1 ? Math.min(a.length, b.length) : line;
    console.error(
      `src/types/api.gen.ts is out of date with the backend schema (first difference at line ${at + 1}):\n` +
        `  committed: ${a[at] ?? '(end of file)'}\n  generated: ${b[at] ?? '(end of file)'}\n` +
        'Run `npm run types:gen` and commit the result.',
    );
    process.exit(1);
  }
}
