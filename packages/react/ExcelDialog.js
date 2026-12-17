import React, { useEffect, useRef, useState } from 'react';
const h = React.createElement;

export function ExcelDialog({ client, locale, onClose, onCreated, onError }) {
  const zh = String(locale || 'zh').startsWith('zh');
  const t = (left, right) => zh ? left : right;
  const [file, setFile] = useState(null), [preview, setPreview] = useState(null);
  const [sheet, setSheet] = useState(''), [tableId, setTableId] = useState(() => `import_${globalThis.crypto?.randomUUID?.().replaceAll('-', '') || Date.now()}`);
  const [error, setError] = useState(null), [busy, setBusy] = useState(false);
  const [owner, setOwner] = useState(client);
  const visiblePreview = owner === client ? preview : null;
  const scope = useRef(null);
  useEffect(() => {
    const controller = new AbortController(); controller.owner = client; scope.current = controller;
    setOwner(client); setFile(null); setPreview(null); setSheet(''); setError(null); setBusy(false);
    return () => { controller.abort(); if (scope.current === controller) scope.current = null; };
  }, [client]);
  const load = async (nextFile, nextSheet) => {
    const controller = scope.current;
    if (!nextFile || !controller || controller.owner !== client) return;
    setBusy(true); setError(null); setPreview(null);
    try {
      if (!nextFile.name.toLowerCase().endsWith('.xlsx') || nextFile.size > 5 * 1024 * 1024) throw new Error(t('请选择不超过 5MB 的 .xlsx 文件。', 'Choose an .xlsx file up to 5MB.'));
      const bytes = new Uint8Array(await nextFile.arrayBuffer()); let binary = '';
      for (let start = 0; start < bytes.length; start += 8192) binary += String.fromCharCode(...bytes.subarray(start, start + 8192));
      const result = await client.previewExcel({ contentBase64: btoa(binary), filename: nextFile.name, ...(nextSheet ? { sheetName: nextSheet } : {}) }, { signal: controller.signal });
      if (controller.signal.aborted) return;
      setPreview(result); if (!nextSheet) setSheet(result.sheets[0]?.name || '');
    } catch (failure) { if (!controller.signal.aborted) { setError(failure.message); onError?.(failure); } }
    finally { if (!controller.signal.aborted) setBusy(false); }
  };
  const create = async () => {
    const controller = scope.current;
    if (!visiblePreview || !tableId.trim() || busy || !controller || controller.owner !== client) return;
    setBusy(true); setError(null);
    try {
      const result = await client.createTable({ tableId: tableId.trim(), table: visiblePreview.table }, { signal: controller.signal });
      if (!controller.signal.aborted) onCreated(result.tableId);
    } catch (failure) { if (!controller.signal.aborted) { setError(failure.message); onError?.(failure); setBusy(false); } }
  };
  return h('section', { className: 'aitable-excel-dialog aitable-surface', role: 'dialog', 'aria-modal': true, 'aria-label': t('导入 Excel', 'Import Excel'), 'aria-busy': busy },
    h('div', { className: 'aitable-panel-heading' }, h('h3', null, t('导入 Excel', 'Import Excel')), h('button', { type: 'button', onClick: onClose }, t('关闭', 'Close'))),
    h('input', { type: 'file', accept: '.xlsx', 'aria-label': t('选择 Excel 文件', 'Choose Excel file'), disabled: busy, onChange: (event) => { const next = event.target.files[0]; setFile(next); setSheet(''); void load(next, ''); } }),
    error && h('p', { role: 'alert', className: 'aitable-error' }, error),
    visiblePreview && h(React.Fragment, null,
      h('label', null, t('工作表', 'Worksheet'), h('select', { 'aria-label': t('工作表', 'Worksheet'), value: sheet, disabled: busy, onChange: (event) => { setSheet(event.target.value); void load(file, event.target.value); } }, ...visiblePreview.sheets.map((item) => h('option', { key: item.name, value: item.name }, item.name)))),
      h('label', null, t('新表 ID', 'New table ID'), h('input', { 'aria-label': t('新表 ID', 'New table ID'), value: tableId, disabled: busy, onChange: (event) => setTableId(event.target.value) })),
      h('p', null, `${visiblePreview.table.rows.length} ${t('行', 'rows')} · ${visiblePreview.table.columns.length} ${t('列', 'columns')}`),
      ...(visiblePreview.warnings || []).map((warning, index) => h('p', { key: index }, warning)),
      h('div', { className: 'aitable-excel-preview' }, h('table', null, h('thead', null, h('tr', null, ...visiblePreview.table.columns.map((column) => h('th', { key: column.key }, column.title)))), h('tbody', null, ...visiblePreview.table.rows.slice(0, 5).map((row) => h('tr', { key: row.id }, ...visiblePreview.table.columns.map((column) => h('td', { key: column.key }, String(row.cells[column.key] ?? '')))))))),
      h('button', { type: 'button', disabled: busy || !tableId.trim(), onClick: create }, t('确认创建新表', 'Create table from preview'))));
}
