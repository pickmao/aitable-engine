import { spawnSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';

const destination = resolve('outputs/npm');
mkdirSync(destination, { recursive: true });
if (!process.env.npm_execpath) throw new Error('Run this command with npm run pack:developer.');
for (const workspace of ['@aitable/client', '@aitable/agent-tools', '@aitable/react']) {
  const result = spawnSync(process.execPath, [process.env.npm_execpath, 'pack', '--workspace', workspace,
    '--pack-destination', destination], { stdio: 'inherit' });
  if (result.status !== 0) process.exit(result.status ?? 1);
}
