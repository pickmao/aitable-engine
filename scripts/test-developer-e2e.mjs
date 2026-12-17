import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync } from 'node:fs';
import { mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import net from 'node:net';
import { resolve, join } from 'node:path';
import { randomBytes, randomUUID } from 'node:crypto';
import { chromium } from 'playwright-core';
import { createClient } from '@aitable/client';
import { signDelegation } from '../examples/react-self-hosted/server.mjs';

const root = resolve('.');
const taskId = randomUUID().slice(0, 8);
const output = resolve('outputs/developer-e2e', taskId);
mkdirSync(output, { recursive: true });
const secret = randomBytes(32).toString('hex');
const password = randomBytes(24).toString('hex');
const children = []; const diagnostics = []; let container; let browser; let testPage;
const sanitize = value => String(value).replaceAll(secret, '[redacted]').replaceAll(password, '[redacted]');
function command(binary, args, options = {}) {
  const result = spawnSync(binary, args, { encoding: 'utf8', timeout: 90_000, ...options });
  if (result.status !== 0) throw new Error(sanitize(`${binary} failed: ${result.stderr || result.stdout || result.error}`));
  return result.stdout.trim();
}
async function freePort() {
  const server = net.createServer(); await new Promise(resolveReady => server.listen(0, '127.0.0.1', resolveReady));
  const port = server.address().port; await new Promise(resolveClose => server.close(resolveClose)); return port;
}
const pause = ms => new Promise(resolvePause => setTimeout(resolvePause, ms));
async function waitFor(test, label, milliseconds = 60_000) {
  const end = Date.now() + milliseconds;
  while (Date.now() < end) { if (await test()) return; await pause(200); }
  throw new Error(`Timed out: ${label}`);
}
function background(binary, args, options) {
  const child = spawn(binary, args, { stdio: ['ignore', 'pipe', 'pipe'], ...options });
  let outputText = '';
  child.stdout.on('data', value => { outputText += value; }); child.stderr.on('data', value => { outputText += value; });
  children.push(child); diagnostics.push(() => sanitize(outputText)); return { child, output: () => sanitize(outputText) };
}
async function waitForEngine(url, label) {
  const started = Date.now();
  const observed = { label, url, polls: 0, elapsedMs: 0, lastStatus: null, lastResponse: null, lastError: null };
  diagnostics.push(() => sanitize(JSON.stringify({ engineReadiness: observed }, null, 2)));
  console.log(`Waiting for ${label} (180 second limit)`);
  await waitFor(async () => {
    observed.polls++; observed.elapsedMs = Date.now() - started;
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(5000) });
      observed.lastStatus = response.status;
      observed.lastResponse = (await response.text()).slice(0, 65536);
      observed.lastError = null;
      return response.ok;
    } catch (error) {
      observed.lastError = `${error.name}: ${error.message}`;
      return false;
    }
  }, label, 180_000);
}

try {
  // Only this newly created disposable container is removed in finally.
  container = command('docker', ['run', '--rm', '-d', '--name', `aitable-developer-test-${taskId}`,
    '--label', 'aitable.developer-test=true', '-e', 'POSTGRES_DB=aitable_test', '-e', 'POSTGRES_USER=aitable_test',
    '-e', `POSTGRES_PASSWORD=${password}`, '-p', '127.0.0.1::5432', 'postgres:17']);
  assert.match(container, /^[a-f0-9]{64}$/);
  await waitFor(async () => spawnSync('docker', ['exec', container, 'pg_isready', '-U', 'aitable_test', '-d', 'aitable_test'], { stdio: 'ignore' }).status === 0, 'PostgreSQL');
  const databasePort = JSON.parse(command('docker', ['inspect', '--format', '{{json .NetworkSettings.Ports}}', container]))['5432/tcp'][0].HostPort;
  const enginePort = await freePort(); const hostPort = await freePort();
  const origin = `http://127.0.0.1:${hostPort}`;
  const apiUrl = `http://127.0.0.1:${enginePort}/integrations/v1`;
  const env = { ...process.env,
    AITABLE_ENV: 'production', AITABLE_DEPLOYMENT_MODE: 'developer', AITABLE_SINGLE_USER_ID: '',
    AITABLE_STORAGE_ADAPTER_FACTORY: '', CUSTOMER_AUTH_MODULE: '', CUSTOMER_AGENT_MODULE: '',
    AITABLE_DEVELOPER_JWT_SECRET: secret, AITABLE_DEVELOPER_JWT_ISSUER: 'customer-app',
    AITABLE_DEVELOPER_JWT_AUDIENCE: 'aitable-engine', AITABLE_DEVELOPER_JWT_SESSION_VERSION: '1',
    TABLE_V2_POSTGRES_DSN: `postgresql://aitable_test:${password}@127.0.0.1:${databasePort}/aitable_test`,
    TABLE_V2_JWT_SECRET: randomBytes(32).toString('hex'), FORM_PUBLIC_TOKEN_SECRET: randomBytes(32).toString('hex'),
    AITABLE_HEADLESS_CURSOR_SECRET: randomBytes(32).toString('hex'),
    TABLE_V2_CORS_ORIGINS: origin, TABLE_V2_ALLOWED_HOSTS: '127.0.0.1,localhost',
    TABLE_V2_AUTH_MODE: 'required', TABLE_V2_DIRECT_WRITE_MODE: 'disabled', TABLE_V2_DEBUG_API_ENABLED: 'false',
    TABLE_V2_LEGACY_API_ENABLED: 'false', TABLE_AGENT_ENABLED: 'false', GUEST_AGENT_ENABLED: 'false', SAAS_AUTH_ENABLED: 'false',
    SAAS_REGISTRATION_ENABLED: 'false',
    AITABLE_REQUEST_LOG_ENABLED: 'false', NODE_ENV: 'development',
  };
  for (const name of ['TABLE_V2', 'CHANGE_SET_V2', 'WORKSPACE_V2', 'COLLABORATION_V2', 'FORM_V2', 'EXCEL_IMPORT_PLAN', 'EXCEL_IMPORT_AUDIT', 'PRODUCT_AUDIT_V2', 'TABLE_EVENT_V2']) {
    env[`${name}_STORE_BACKEND`] = 'postgres';
    env[`${name}_POSTGRES_DSN`] = env.TABLE_V2_POSTGRES_DSN;
  }
  console.log('Running customer PostgreSQL migrations');
  const migration = JSON.parse(command('python', ['scripts/postgres_migrate.py'], { cwd: root, env }));
  assert.equal(migration.upToDate, true);
  assert.equal(JSON.parse(command('python', ['scripts/postgres_migrate.py', '--check'], { cwd: root, env })).upToDate, true);
  assert.equal(command('docker', ['exec', container, 'psql', '-U', 'aitable_test', '-d', 'aitable_test', '-Atc', "SELECT to_regclass('saas.users')"]), '');

  let engine = background('python', ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(enginePort), '--no-access-log'], { cwd: root, env });
  await waitForEngine(`http://127.0.0.1:${enginePort}/api/health/ready`, 'engine readiness');
  const host = background(process.execPath, ['examples/react-self-hosted/server.mjs'], { cwd: root, env: { ...env,
    PORT: String(hostPort), APP_ORIGIN: origin, AITABLE_ENGINE_URL: apiUrl, AGENT_RUN_DIRECTORY: join(output, 'agent-runs') } });
  await waitFor(async () => { try { return (await fetch(`${origin}/api/session`)).ok; } catch { return false; } }, 'customer BFF');

  const executablePath = [process.env.CHROME_PATH, 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Microsoft/Edge/Application/msedge.exe'].find(value => value && existsSync(value));
  if (!executablePath) throw new Error('Set CHROME_PATH to a browser executable for E2E verification.');
  browser = await chromium.launch({ executablePath, headless: true });
  const context = await browser.newContext(); const page = await context.newPage(); testPage = page;
  const browserErrors = []; const externalRequests = [];
  page.on('pageerror', error => browserErrors.push(String(error)));
  context.on('request', request => { if (new URL(request.url()).origin !== origin) externalRequests.push(request.url()); });
  await page.goto(origin);
  await page.getByTestId('host-status').filter({ hasText: '已连接' }).waitFor();
  await page.getByRole('gridcell', { name: '报价: 100', exact: true }).waitFor();
  assert.equal(await page.locator('iframe').count(), 0, 'must render native React, not iframe');
  await page.screenshot({ path: join(output, 'native-component.png'), fullPage: true });
  // Concrete accessible selectors are checked against the actual npm component.
  await page.getByRole('gridcell', { name: '报价: 100', exact: true }).dblclick();
  await page.getByRole('textbox', { name: /^(编辑单元格|Edit cell)$/ }).fill('125');
  await page.getByRole('textbox', { name: /^(编辑单元格|Edit cell)$/ }).press('Enter');
  await page.getByRole('button', { name: /确认并保存|Approve and save/ }).click();
  await page.getByTestId('host-status').filter({ hasText: '已保存' }).waitFor();
  await page.getByRole('gridcell', { name: '报价: 125', exact: true }).waitFor();

  await page.getByRole('textbox', { name: /消息|Message|Agent/ }).fill('报价上调 5%');
  await page.getByRole('button', { name: /发送|Send/ }).click();
  await page.getByRole('button', { name: /查看差异|View proposal|查看提案/ }).click();
  await page.getByRole('button', { name: /确认并保存|Approve and save/ }).click();
  await page.getByRole('gridcell', { name: '报价: 131.25', exact: true }).waitFor();
  await waitFor(async () => (await page.getByText('表格已有新版本。发生冲突时请刷新并重新创建提案。').count()) === 0,
    'own commit must not leave a stale-version warning');
  await page.screenshot({ path: join(output, 'agent-committed.png'), fullPage: true });
  assert.deepEqual(browserErrors, []);
  assert.deepEqual(externalRequests, [], 'customer page must not require external resources');

  const now = Math.floor(Date.now() / 1000);
  const claims = { iss: 'customer-app', aud: 'aitable-engine', sub: 'demo-owner', tenantId: 'demo-customer',
    workspaceId: 'demo-workspace', tableIds: ['demo-orders', `roundtrip-${taskId}`, `imported-${taskId}`], scopes: ['table:read', 'table:create', 'table:export', 'change_set:read', 'change_set:write', 'change_set:review', 'change_set:commit'],
    actorType: 'user', sessionVersion: 1, iat: now, exp: now + 300, jti: randomUUID() };
  const client = createClient({ baseUrl: apiUrl, getHeaders: async () => {
    const issued = Math.floor(Date.now() / 1000);
    return { Authorization: `Bearer ${signDelegation({ ...claims, iat: issued, exp: issued + 300 }, secret)}` };
  } });
  const description = await client.getTable('demo-orders');
  const history = await client.getHistory('demo-orders');
  assert.equal(history.items.length, 2);
  const undo = await client.createUndoProposal('demo-orders', {}, { idempotencyKey: `undo-${taskId}` });
  await client.reviewChangeSet(undo.changeSetId, { decision: 'approve', revision: undo.revision, contentDigest: undo.contentDigest });
  const undoReceipt = await client.commitChangeSet(undo.changeSetId, { revision: undo.revision, contentDigest: undo.contentDigest }, { idempotencyKey: `undo-commit-${taskId}` });
  assert.ok(undoReceipt.version > description.version);
  assert.equal((await client.queryTable('demo-orders', { columns: ['quote'] })).rows[0].cells.quote, 125);

  engine.child.kill(); await pause(500);
  engine = background('python', ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(enginePort), '--no-access-log'], { cwd: root, env });
  await waitForEngine(`http://127.0.0.1:${enginePort}/api/health/ready`, 'engine restart');
  assert.equal((await client.queryTable('demo-orders', { columns: ['quote'] })).rows[0].cells.quote, 125);
  assert.equal((await client.getHistory('demo-orders')).items.length, 3);
  const retry = await client.commitChangeSet(undo.changeSetId, { revision: undo.revision, contentDigest: undo.contentDigest }, { idempotencyKey: `undo-commit-${taskId}` });
  assert.equal(retry.transactionId, undoReceipt.transactionId);

  console.log('Verifying migrated clipboard, formatting and merged-cell interactions');
  await page.reload();
  await page.getByRole('gridcell', { name: '报价: 125', exact: true }).waitFor();
  const chooseRange = async (address) => {
    const nameBox = page.getByRole('textbox', { name: /定位单元格或区域|Go to cell or range/ });
    await nameBox.fill(address); await nameBox.press('Enter');
  };
  const confirmProposal = async (label) => {
    const version = (await client.getTableSnapshot('demo-orders')).snapshotVersion;
    await page.getByRole('button', { name: /确认并保存|Approve and save/ }).click();
    let saved;
    await waitFor(async () => {
      saved = await client.getTableSnapshot('demo-orders');
      return saved.snapshotVersion === version + 1;
    }, label);
    await waitFor(async () => (await page.locator('.aitable-status').innerText()).includes(`版本 ${saved.snapshotVersion}`), `${label} browser refresh`);
    return saved;
  };
  const openMergeMenu = async () => {
    const summary = page.locator('summary').filter({ hasText: /^(行列与合并|Rows & merge)$/ });
    if (await summary.evaluate(element => !element.parentElement.open)) await summary.click();
  };
  await chooseRange('B1:B2');
  assert.equal(await page.locator('[role="gridcell"][aria-selected="true"]').count(), 2);
  await page.locator('.grid-viewport').evaluate(element => {
    const clipboardData = new DataTransfer();
    clipboardData.setData('text/plain', '150\r\n250');
    element.dispatchEvent(new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true }));
  });
  await page.getByRole('button', { name: /确认并保存|Approve and save/ }).waitFor();
  assert.deepEqual((await client.getTableSnapshot('demo-orders')).table.rows.map(row => row.cells.quote), [125, 200], 'paste remains a proposal until approved');
  const pasted = await confirmProposal('clipboard commit');
  assert.deepEqual(pasted.table.rows.map(row => row.cells.quote), [150, 250]);
  await page.getByRole('gridcell', { name: '报价: 150', exact: true }).waitFor();
  await page.getByRole('gridcell', { name: '报价: 250', exact: true }).waitFor();

  await chooseRange('B1:B2');
  await page.getByRole('button', { name: /^(加粗|Bold)$/ }).click();
  assert.equal((await client.getTableSnapshot('demo-orders')).table.rows[0].format?.cellFormats?.quote?.fontWeight, undefined, 'formatting is not applied optimistically');
  const formatted = await confirmProposal('format commit');
  for (const row of formatted.table.rows) assert.equal(row.format.cellFormats.quote.fontWeight, 'bold');
  await waitFor(async () => (await page.getByRole('gridcell', { name: '报价: 150', exact: true }).evaluate(element => getComputedStyle(element).fontWeight)) === '700', 'bold cell presentation');

  await chooseRange('A1:B1'); await openMergeMenu();
  await page.getByRole('button', { name: /^(合并单元格|Merge cells)$/ }).click();
  assert.equal((await client.getTableSnapshot('demo-orders')).table.merges?.length || 0, 0, 'merge is not applied before confirmation');
  const merged = await confirmProposal('merge commit');
  assert.equal(merged.table.merges.length, 1);
  assert.equal(merged.table.rows[0].cells.quote, 150, 'covered cell values survive merging');
  await waitFor(async () => (await page.locator('[data-row-id="supplier_1"][data-column-key="supplier"]').getAttribute('colspan')) === '2', 'merged cell span');
  assert.equal(await page.locator('[data-row-id="supplier_1"][data-column-key="quote"]').count(), 0);

  await chooseRange('A1'); await openMergeMenu();
  await page.getByRole('button', { name: /^(取消合并|Unmerge cells)$/ }).click();
  const unmerged = await confirmProposal('unmerge commit');
  assert.equal(unmerged.table.merges?.length || 0, 0);
  await page.getByRole('gridcell', { name: '报价: 150', exact: true }).waitFor();
  assert.equal(await page.locator('[data-row-id="supplier_1"][data-column-key="supplier"]').getAttribute('colspan'), null);
  await page.screenshot({ path: join(output, 'workbench-migrated.png'), fullPage: true });

  const exported = await client.exportTableXlsx('demo-orders', { snapshotVersion: unmerged.snapshotVersion });
  const workbook = Buffer.from(exported.contentBase64, 'base64');
  assert.equal(workbook.subarray(0, 2).toString(), 'PK');
  await writeFile(join(output, 'workbench-roundtrip.xlsx'), workbook);
  const preview = await client.previewExcel({ filename: exported.filename, contentBase64: exported.contentBase64 });
  const importedQuote = preview.table.columns.find(column => column.title === '报价');
  assert.ok(importedQuote, 'export preserves the quote column title');
  assert.deepEqual(preview.table.rows.map(row => row.cells[importedQuote.key]), [150, 250]);
  const imported = await client.createTable({ tableId: `roundtrip-${taskId}`, table: preview.table });
  const importedSnapshot = await client.getTableSnapshot(imported.tableId);
  assert.deepEqual(importedSnapshot.table.rows.map(row => row.cells[importedQuote.key]), [150, 250]);

  console.log('Verifying customer-hosted Excel preview, worksheet selection and table navigation');
  await page.getByRole('button', { name: /^(导入 Excel|Import Excel)$/ }).click();
  const excelDialog = page.getByRole('dialog', { name: /^(导入 Excel|Import Excel)$/ });
  await excelDialog.getByLabel(/选择 Excel 文件|Choose Excel file/).setInputFiles(join(output, 'workbench-roundtrip.xlsx'));
  await excelDialog.getByRole('combobox', { name: /工作表|Worksheet/ }).waitFor();
  await excelDialog.getByRole('combobox', { name: /工作表|Worksheet/ }).selectOption(preview.sheetName);
  await excelDialog.getByRole('textbox', { name: /新表 ID|New table ID/ }).waitFor();
  await excelDialog.getByRole('textbox', { name: /新表 ID|New table ID/ }).fill(`imported-${taskId}`);
  await excelDialog.getByRole('button', { name: /^(确认创建新表|Create table from preview)$/ }).click();
  await page.locator(`[data-testid="aitable-root"][data-table-id="imported-${taskId}"]`).waitFor();
  await page.getByRole('gridcell', { name: '报价: 150', exact: true }).waitFor();
  await page.locator(`.aitable-table-navigation [data-table-target="imported-${taskId}"]`).first().waitFor();
  const uiImported = await client.getTableSnapshot(`imported-${taskId}`);
  const uiQuote = uiImported.table.columns.find(column => column.title === '报价');
  assert.ok(uiQuote);
  assert.deepEqual(uiImported.table.rows.map(row => row.cells[uiQuote.key]), [150, 250]);
  await page.screenshot({ path: join(output, 'workbench-imported.png'), fullPage: true });
  console.log('Verifying blank-table creation through the component shell');
  await page.getByRole('button', { name: '新建表格', exact: true }).click();
  const blankDialog = page.getByRole('dialog', { name: '新建表格', exact: true });
  await blankDialog.getByRole('textbox', { name: '表格名称', exact: true }).fill('客户新建空表');
  await blankDialog.getByRole('button', { name: '创建表格', exact: true }).click();
  await blankDialog.waitFor({ state: 'hidden' });
  const blankTableId = await page.locator('[data-testid="aitable-root"]').getAttribute('data-table-id');
  assert.match(blankTableId, /^table-/);
  await page.locator(`.aitable-table-navigation [data-table-target="${blankTableId}"]`).first().waitFor();
  const blankMetadata = await page.evaluate(async id => {
    const response = await fetch(`/api/aitable/tables/${encodeURIComponent(id)}`);
    if (!response.ok) throw new Error('Cannot read the newly created table');
    return (await response.json()).data;
  }, blankTableId);
  assert.equal(blankMetadata.name, '客户新建空表');
  assert.equal(blankMetadata.rowCount, 0);
  assert.equal(blankMetadata.columns[0].key, 'name');
  await page.screenshot({ path: join(output, 'workbench-created.png'), fullPage: true });
  const finalHistory = await client.getHistory('demo-orders');
  assert.equal(finalHistory.items.length, 7, 'four migrated operations append four committed history entries');
  assert.deepEqual(browserErrors, []);
  assert.deepEqual(externalRequests, [], 'migrated workbench must remain customer-hosted');
  await writeFile(join(output, 'evidence.json'), JSON.stringify({ nativeReact: true, ownPostgres: true, ownAgentModule: true,
    noVendorRequests: true, restartRecovered: true, retryDeduplicated: true, historyTransactions: 3,
    migratedClipboard: true, migratedFormatting: true, migratedMerge: true, migratedUnmerge: true,
    proposalOnlyUntilApproved: true, xlsxExportPreviewCreateRoundTrip: true,
    uiXlsxImport: true, catalogRefreshAfterImport: true, blankTableCreatedViaShell: true,
    finalHistoryTransactions: finalHistory.items.length, finalQuoteValues: [150, 250],
    workbenchScreenshot: 'workbench-migrated.png' }, null, 2));
  console.log(`Developer E2E passed. Evidence: ${output}`);
} catch (error) {
  if (testPage) {
    await testPage.screenshot({ path: join(output, 'failure.png'), fullPage: true }).catch(() => {});
    await writeFile(join(output, 'failure-ui.txt'), await testPage.locator('body').innerText()).catch(() => {});
  }
  await writeFile(join(output, 'runtime.log'), diagnostics.map(value => value()).join('\n')).catch(() => {});
  throw error;
} finally {
  await browser?.close();
  for (const child of children) if (child.exitCode === null) child.kill();
  if (container && /^[a-f0-9]{64}$/.test(container)) spawnSync('docker', ['rm', '-f', container], { stdio: 'ignore' });
}
