import React, { useEffect, useRef, useState } from 'react';
import { AITableError } from '@aitable/client';

const h = React.createElement;
export function CreateTableDialog({ client, locale, onClose, onCreated, onError }) {
  const zh = String(locale || 'zh-CN').startsWith('zh');
  const copy = (cn, en) => zh ? cn : en;
  const [name, setName] = useState(copy('未命名表格', 'Untitled table'));
  const [busy, setBusy] = useState(false), [error, setError] = useState(null);
  const panel = useRef(null), active = useRef(null), request = useRef(null);
  useEffect(() => {
    const controller = new AbortController(); active.current = controller;
    const previous = document.activeElement;
    const input = panel.current?.querySelector('input'); input?.focus(); input?.select();
    return () => { controller.abort(); if (active.current === controller) active.current = null; if (previous?.isConnected) previous.focus?.(); };
  }, [client]);
  const create = async (event) => {
    event.preventDefault(); const controller = active.current;
    if (!controller || controller.signal.aborted || busy || !name.trim()) return;
    setBusy(true); setError(null);
    if (!request.current) {
      const suffix = globalThis.crypto?.randomUUID?.() || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
      request.current = { key: `create-${suffix}`, input: { tableId: `table-${suffix}`, table: {
        meta: { version: 'tablespec.v2', name: name.trim(), locale: locale || 'zh-CN' },
        columns: [{ id: 'c_name', key: 'name', title: copy('名称', 'Name'), type: 'text' }],
        columnOrder: ['c_name'], rows: [], summaries: [], version: 1,
      } } };
    }
    try {
      const pending = request.current;
      let result;
      try { result = await client.createTable(pending.input, { idempotencyKey: pending.key, signal: controller.signal }); }
      catch (failure) {
        // A lost response can leave the empty table saved. Recover that exact
        // generated ID without creating a second table or changing the request.
        if (active.current === controller && !controller.signal.aborted && typeof client.getTable === 'function' && (failure.retryable || failure.status === 409)) {
          try {
            const existing = await client.getTable(pending.input.tableId, { signal: controller.signal });
            if (existing.tableId === pending.input.tableId && existing.name === pending.input.table.meta.name && existing.version === 1 && existing.rowCount === 0 && existing.columns?.length === 1 && existing.columns[0].key === 'name' && existing.columns[0].type === 'text') result = existing;
          } catch { /* Keep the original create failure available for retry. */ }
        }
        if (!result) throw failure;
      }
      if (active.current !== controller || controller.signal.aborted) return;
      if (result?.tableId !== pending.input.tableId) throw new AITableError({ code: 'INVALID_RESPONSE', message: copy('服务返回了不匹配的表格。', 'The service returned an unrelated table.') });
      onCreated(result.tableId);
    } catch (failure) {
      if (active.current !== controller || controller.signal.aborted) return;
      const normalized = failure instanceof AITableError ? failure : new AITableError({ code: failure.code || 'CLIENT_ERROR', message: failure.message || String(failure), retryable: failure.retryable ?? true, status: failure.status, cause: failure });
      setBusy(false); setError(normalized); onError?.(normalized);
    }
  };
  return h('div', { className: 'aitable-modal-backdrop' }, h('section', {
    ref: panel, role: 'dialog', 'aria-modal': true, 'aria-label': copy('新建表格', 'Create table'), className: 'aitable-create-dialog aitable-surface',
    onKeyDown(event) {
      if (event.key === 'Escape' && !busy) { event.preventDefault(); onClose(); }
      if (event.key !== 'Tab') return;
      const controls = [...panel.current.querySelectorAll('input:not(:disabled),button:not(:disabled)')];
      const first = controls[0], last = controls.at(-1);
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    },
  }, h('h2', null, copy('新建表格', 'Create table')),
  h('form', { onSubmit: create }, h('label', null, copy('表格名称', 'Table name'), h('input', { 'aria-label': copy('表格名称', 'Table name'), value: name, maxLength: 160, disabled: busy || Boolean(request.current), onChange: (event) => setName(event.target.value) })),
    error && h('p', { role: 'alert', className: 'aitable-error' }, error.message || String(error)),
    h('div', { className: 'aitable-dialog-actions' }, h('button', { type: 'button', disabled: busy, onClick: onClose }, copy('取消', 'Cancel')),
      h('button', { type: 'submit', className: 'aitable-primary', disabled: busy || !name.trim() }, busy ? copy('创建中…', 'Creating…') : copy('创建表格', 'Create table'))))));
}
