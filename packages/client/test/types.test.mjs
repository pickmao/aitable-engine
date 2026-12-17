import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

test('public TypeScript API keeps existing proposals and restricts grid operations', () => {
  const require = createRequire(import.meta.url);
  const result = spawnSync(process.execPath, [
    require.resolve('typescript/bin/tsc'),
    '--noEmit', '--strict', '--skipLibCheck', '--target', 'ES2022',
    '--module', 'NodeNext', '--moduleResolution', 'NodeNext',
    '--lib', 'ES2022,DOM,DOM.Iterable',
    fileURLToPath(new URL('./fixtures/public-types.ts', import.meta.url)),
  ], { encoding: 'utf8' });
  assert.equal(result.status, 0, result.error?.message ?? `${result.stdout}\n${result.stderr}`);
});
