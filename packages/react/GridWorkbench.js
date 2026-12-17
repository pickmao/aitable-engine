import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  useGridEditing, GridEditToolbar, GridNameBox, SelectionStatusBar, GridResizeHandle,
  useGridFill, usePersonalFreeze, getOrderedColumns, getVisibleRows, getRangeFromCells, getColumnLabel,
  getGridCellColumn, getColumnWidthStyle, getRowHeightStyle, getFrozenCellStyle,
  getMergedCellRenderInfo, getMergedCellFocus, getSelectionMergeAction, buildMergeOperation,
  applyGridView, navigateGrid, autoFitOperations, getGridResizeValue, clampGridResizeValue,
  buildGridResizeOperation, renderCellValue, WorkbenchIcon,
} from './workbench/index.js';

const h = React.createElement;
const emptyView = () => ({ filters: [], filterJoin: 'and', sorts: [] });
const key = (row, column) => JSON.stringify([row, column]);
const HEADER_HEIGHT = 36;
const ROW_HEIGHT = 35;
const ROW_HEADER_WIDTH = 58;

// Auto table layout distributes unused width among every column, including
// the row number column. Frozen offsets must follow rendered geometry rather
// than the preferred CSS widths or persisted resize values.
function useRenderedGeometry(viewport, rows, columns, version, resizePreview) {
  const [geometry, setGeometry] = useState(null);
  useLayoutEffect(() => {
    const area = viewport.current;
    if (!area) return undefined;
    let active = true, frame = null;
    const requestFrame = window.requestAnimationFrame?.bind(window);
    const cancelFrame = window.cancelAnimationFrame?.bind(window);
    const measure = () => {
      frame = null;
      if (!active) return;
      const rowHeaders = new Map([...area.querySelectorAll('[data-grid-row-header]')].map((node) => [node.dataset.gridRowHeader, node]));
      const columnHeaders = new Map([...area.querySelectorAll('[data-grid-column-header]')].map((node) => [node.dataset.gridColumnHeader, node]));
      const next = {
        headerHeight: area.querySelector('thead')?.getBoundingClientRect().height || HEADER_HEIGHT,
        rowHeaderWidth: area.querySelector('.row-header-corner')?.getBoundingClientRect().width || ROW_HEADER_WIDTH,
        rowSizes: rows.map((row) => rowHeaders.get(row.id)?.getBoundingClientRect().height || Number(row.format?.heightPx) || ROW_HEIGHT),
        columnSizes: columns.map((column) => columnHeaders.get(column.id)?.getBoundingClientRect().width || getGridResizeValue('column', column)),
      };
      setGeometry((previous) => JSON.stringify(previous) === JSON.stringify(next) ? previous : next);
    };
    const schedule = () => {
      if (!active) return;
      if (!requestFrame) { measure(); return; }
      if (frame != null) cancelFrame?.(frame);
      frame = requestFrame(measure);
    };
    const Observer = globalThis.ResizeObserver || window.ResizeObserver;
    const observer = typeof Observer === 'function' ? new Observer(schedule) : null;
    for (const node of [area, area.querySelector('table'), area.querySelector('thead'),
      area.querySelector('.row-header-corner'), ...area.querySelectorAll('[data-grid-column-header]')]) {
      if (node) observer?.observe(node);
    }
    measure();
    window.addEventListener('resize', schedule);
    document.fonts?.ready?.then(schedule);
    return () => {
      active = false;
      if (frame != null) cancelFrame?.(frame);
      observer?.disconnect();
      window.removeEventListener('resize', schedule);
    };
  }, [viewport, rows, columns, version, resizePreview]);
  return geometry || { headerHeight: HEADER_HEIGHT, rowHeaderWidth: ROW_HEADER_WIDTH,
    rowSizes: rows.map((row) => Number(row.format?.heightPx) || ROW_HEIGHT),
    columnSizes: columns.map((column) => getGridResizeValue('column', column)) };
}

/** Original workbench interactions with an injected, proposal-only write boundary. */
export function GridWorkbench({ table: input, tableId, locale, editable, busy, onOperations,
  onSelectionChange, onError, onReload, onUndo, onRedo, canUndo, canRedo,
  parseValue, displayValue, labels, toggleNavigation, toggleAgent, toolbar = true, scopeKey }) {
  const lang = String(locale).startsWith('zh') ? 'zh' : 'en';
  const copy = (zh, en) => lang === 'zh' ? zh : en;
  const table = useMemo(() => ({ ...input,
    columns: input.columns.map((column) => ({ ...column, id: column.id || column.key })),
    columnOrder: input.columnOrder || input.columns.map((column) => column.id || column.key),
  }), [input]);
  const columns = useMemo(() => getOrderedColumns(table), [table]);
  const [view, setView] = useState(emptyView);
  const rows = useMemo(() => applyGridView(getVisibleRows(table), view), [table, view]);
  const [anchor, setAnchor] = useState(null), [focus, setFocus] = useState(null);
  const [editing, setEditing] = useState(null), [formula, setFormula] = useState('');
  const [message, setMessage] = useState('');
  const [resizePreview, setResizePreview] = useState(null);
  const [columnLayout, setColumnLayout] = useState(null);
  const viewport = useRef(null), cells = useRef(new Map()), drag = useRef(false), moved = useRef(false);
  const resize = useRef(null), live = useRef(null);
  const geometry = useRenderedGeometry(viewport, rows, columns, table.version, resizePreview);
  live.current = { tableId, version: table.version, busy, editable, onOperations, onError };
  const range = useMemo(() => getRangeFromCells(anchor, focus,
    new Map(rows.map((row, i) => [row.id, i])), new Map(columns.map((column, i) => [column.key, i]))), [rows, columns, anchor, focus]);
  const selectedCells = useMemo(() => {
    if (!range) return [];
    const result = [];
    for (let r = range.rowStart; r <= range.rowEnd; r++) for (let c = range.colStart; c <= range.colEnd; c++) {
      const row = rows[r], column = columns[c];
      result.push({ row, column, rowId: row.id, columnKey: column.key, rowIndex: r, columnIndex: c, value: row.cells?.[column.key] });
    }
    return result;
  }, [range, rows, columns]);
  const focusCell = (rowId, columnKey) => {
    const target = getMergedCellFocus({ table, rows, columns, row: rows.find((row) => row.id === rowId), column: columns.find((column) => column.key === columnKey) });
    const focusRow = target?.anchorRowId || rowId, focusColumn = target?.anchorColumnKey || columnKey;
    const cell = cells.current.get(key(focusRow, focusColumn)), area = viewport.current;
    if (!cell) return;
    if (area) {
      const bounds = area.getBoundingClientRect(), cellBounds = cell.getBoundingClientRect();
      const rowIndex = rows.findIndex((row) => row.id === focusRow), columnIndex = columns.findIndex((column) => column.key === focusColumn);
      const frozenWidth = geometry.columnSizes.slice(0, freeze.counts.frozenColumns).reduce((sum, size) => sum + size, 0);
      const frozenHeight = geometry.rowSizes.slice(0, freeze.counts.frozenRows).reduce((sum, size) => sum + size, 0);
      const visibleLeft = bounds.left + area.clientLeft + geometry.rowHeaderWidth + (columnIndex >= freeze.counts.frozenColumns ? frozenWidth : 0);
      const visibleTop = bounds.top + area.clientTop + geometry.headerHeight + (rowIndex >= freeze.counts.frozenRows ? frozenHeight : 0);
      const visibleRight = bounds.left + area.clientLeft + area.clientWidth;
      const visibleBottom = bounds.top + area.clientTop + area.clientHeight;
      if (cellBounds.left < visibleLeft) area.scrollLeft = Math.max(0, area.scrollLeft - (visibleLeft - cellBounds.left));
      else if (cellBounds.right > visibleRight && cellBounds.width <= visibleRight - visibleLeft) area.scrollLeft += cellBounds.right - visibleRight;
      if (cellBounds.top < visibleTop) area.scrollTop = Math.max(0, area.scrollTop - (visibleTop - cellBounds.top));
      else if (cellBounds.bottom > visibleBottom) area.scrollTop += cellBounds.bottom - visibleBottom;
    }
    cell.focus({ preventScroll: true });
  };
  const selectionCallback = useRef(onSelectionChange); selectionCallback.current = onSelectionChange;
  const selectionKey = JSON.stringify([selectedCells.map((cell) => cell.rowId), selectedCells.map((cell) => cell.columnKey)]);
  useEffect(() => {
    selectionCallback.current?.({ rowIds: [...new Set(selectedCells.map((cell) => cell.rowId))], columnKeys: [...new Set(selectedCells.map((cell) => cell.columnKey))] });
    setFormula(selectedCells.length === 1 ? String(selectedCells[0].value ?? '') : '');
  }, [selectionKey, table.version]);
  useEffect(() => { setView(emptyView()); setEditing(null); setMessage(''); }, [tableId]);
  useEffect(() => { setMessage(''); }, [table.version]);
  useEffect(() => { const up = () => { drag.current = false; }; window.addEventListener('mouseup', up); return () => window.removeEventListener('mouseup', up); }, []);
  const fail = (error) => { setMessage(String(error?.message || error)); onError?.(error instanceof Error ? error : new Error(String(error))); };
  const editor = useGridEditing({ table, tableId, rows, columns, range, selectionFocus: focus, selectedCells,
    busy, isReadOnly: !editable, lang, runTransaction: onOperations, onUndo, onRedo, canUndo, canRedo,
    setSelectionAnchor: setAnchor, setSelectionFocus: setFocus, focusCell, setError: setMessage, setStatus: setMessage,
    editing: Boolean(editing), formulaDirty: false, view, setView, gridViewport: viewport });
  const freeze = usePersonalFreeze({ scope: scopeKey || tableId, table, rows, columns });
  editor.freeze = freeze; editor.toggleNavigation = toggleNavigation || (() => {}); editor.toggleChat = toggleAgent || (() => {});
  editor.autoFit = async (kind, ids) => {
    try { const { ops } = autoFitOperations({ kind, ids, rows, columns, viewport: viewport.current }); return editor.commitOperations(ops, copy('自适应行列', 'Auto-fit rows or columns')); }
    catch (error) { fail(error); return false; }
  };
  const fill = useGridFill({ rows, columns, range, tableId, version: table.version, editor, viewport });
  const freezeTable = { ...table, view: { ...table.view, excel: { ...table.view?.excel, freezePane: freeze.counts } } };
  const pinnedLayout = columnLayout?.tableId === tableId ? columnLayout : null;
  const hasSavedWidths = columns.some((column) => Number(column.format?.widthPx) > 0);
  const fixedWidths = pinnedLayout || hasSavedWidths ? columns.map((column) => {
    const savedWidth = Number(column.format?.widthPx) || null, pinned = pinnedLayout?.columns[column.id];
    const width = pinned && pinned.savedWidth === savedWidth ? pinned.width : savedWidth || getGridResizeValue('column', column);
    return resizePreview?.kind === 'column' && resizePreview.id === column.id ? resizePreview.size : width;
  }) : null;
  const fixedRowHeaderWidth = pinnedLayout?.rowHeaderWidth || ROW_HEADER_WIDTH;
  const rowHeaderStyle = fixedWidths ? { width: fixedRowHeaderWidth, minWidth: fixedRowHeaderWidth, maxWidth: fixedRowHeaderWidth } : undefined;
  // An auto-layout table stretches preferred widths to fill its viewport. Pin
  // every rendered track before resizing so one pixel means one rendered pixel.
  // Only the target resize crosses the proposal boundary; the other tracks are
  // local presentation. Persisted widthPx values also replay without stretching.
  const pinColumnLayout = () => {
    const area = viewport.current;
    const headers = new Map([...(area?.querySelectorAll('[data-grid-column-header]') || [])].map((node) => [node.dataset.gridColumnHeader, node]));
    setColumnLayout({ tableId,
      rowHeaderWidth: area?.querySelector('.row-header-corner')?.getBoundingClientRect().width || geometry.rowHeaderWidth,
      columns: Object.fromEntries(columns.map((column, index) => [column.id, {
        width: headers.get(column.id)?.getBoundingClientRect().width || geometry.columnSizes[index],
        savedWidth: Number(column.format?.widthPx) || null,
      }])),
    });
  };
  const columnWidthStyle = (column, index) => ({ ...getColumnWidthStyle(previewedColumn(column)),
    ...(fixedWidths ? { width: fixedWidths[index], minWidth: fixedWidths[index], maxWidth: fixedWidths[index] } : {}) });
  useEffect(() => {
    const move = (event) => {
      const state = resize.current;
      if (!state) return;
      const amount = (state.kind === 'column' ? event.clientX : event.clientY) - state.start;
      state.size = clampGridResizeValue(state.kind, state.original + amount);
      setResizePreview({ ...state });
    };
    const end = async () => {
      const state = resize.current; resize.current = null; setResizePreview(null);
      if (!state || state.tableId !== live.current.tableId || state.version !== live.current.version || live.current.busy || !live.current.editable || state.size === state.original) return;
      try { await live.current.onOperations([buildGridResizeOperation(state.kind, state.id, state.size)], { userIntent: 'Resize rows or columns' }); } catch (error) { live.current.onError?.(error); }
    };
    const cancel = (event) => { if (!event.key || event.key === 'Escape') { resize.current = null; setResizePreview(null); } };
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', end); window.addEventListener('pointercancel', cancel); window.addEventListener('keydown', cancel);
    return () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', end); window.removeEventListener('pointercancel', cancel); window.removeEventListener('keydown', cancel); };
  }, []);
  const resizeHandle = (kind, item, index) => h(GridResizeHandle, { key: 'resize', kind, item, copy, rowNumber: index + 1,
    size: resizePreview?.id === item.id ? resizePreview.size : clampGridResizeValue(kind, (kind === 'column' ? geometry.columnSizes : geometry.rowSizes)[index]), disabled: !editor.canWrite,
    onAutoFit: editor.autoFit,
    onPointerDown(event) { event.preventDefault(); event.stopPropagation(); pinColumnLayout(); const original = renderedResizeValue(kind, item, event.currentTarget); resize.current = { kind, id: item.id, original, size: original, start: kind === 'column' ? event.clientX : event.clientY, tableId, version: table.version }; },
    onKeyDown(event) { if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) return; event.preventDefault(); event.stopPropagation(); pinColumnLayout(); const step = event.shiftKey ? 10 : 1; const sign = ['ArrowLeft', 'ArrowUp'].includes(event.key) ? -1 : 1; void editor.commitOperations([buildGridResizeOperation(kind, item.id, clampGridResizeValue(kind, renderedResizeValue(kind, item, event.currentTarget) + sign * step))], copy('调整行列尺寸', 'Resize rows or columns')); },
  });
  function renderedResizeValue(kind, item, handle) {
    const size = handle?.parentElement?.getBoundingClientRect()[kind === 'column' ? 'width' : 'height'];
    return size > 0 ? clampGridResizeValue(kind, size) : getGridResizeValue(kind, item);
  }
  const previewedColumn = (column) => resizePreview?.kind === 'column' && resizePreview.id === column.id
    ? { ...column, format: { ...column.format, widthPx: resizePreview.size } } : column;
  const select = (row, column, extend = false) => {
    if (busy || editing) return;
    const cell = { rowId: row.id, columnKey: column.key };
    if (!extend || !anchor) setAnchor(cell);
    setFocus(cell);
  };
  const beginEdit = (row, column) => {
    if (!editable || busy || column.writable === false || column.expr || column.type === 'formula') return;
    const value = row.cells?.[column.key] ?? null;
    if (typeof value === 'object' && value !== null) return;
    select(row, column); setEditing({ row, column, value: value == null ? '' : String(value), original: value, dirty: false }); setMessage('');
  };
  const save = async (value) => {
    if (!editing) return;
    try {
      const parsed = value === null ? null : editing.dirty ? parseValue(editing.column, editing.value) : editing.original;
      if (Object.is(parsed, editing.original)) { setEditing(null); return; }
      const result = await onOperations([{ op: 'update_cell', target: { by: 'id', value: editing.row.id }, column_key: editing.column.key, value: parsed }], { userIntent: 'Manual cell edit' });
      if (result?.ok) setEditing(null);
    } catch (error) { fail(Object.assign(error, { code: error.code || 'VALIDATION_FAILED', retryable: false })); }
  };
  const cellKeyDown = (event, row, column, r, c) => {
    if (event.target !== event.currentTarget) return;
    if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Tab', 'Home', 'End', 'PageUp', 'PageDown'].includes(event.key)) {
      event.preventDefault();
      if (busy || editing || !rows.length || !columns.length) return;
      let next;
      if (event.key === 'Tab') {
        // Tab follows rendered cells; covered merge coordinates have no DOM
        // focus stop and must not send focus backwards to the current anchor.
        const step = event.shiftKey ? -1 : 1;
        let position = r * columns.length + c;
        do {
          const candidate = position + step;
          if (candidate < 0 || candidate >= rows.length * columns.length) break;
          position = candidate;
        } while (getMergedCellRenderInfo({ table, rows, columns, row: rows[Math.floor(position / columns.length)], column: columns[position % columns.length] })?.covered);
        next = { rowIndex: Math.floor(position / columns.length), columnIndex: position % columns.length };
      } else {
        next = navigateGrid({ rows, columns, rowIndex: r, columnIndex: c, key: event.key,
          modifier: event.ctrlKey || event.metaKey, pageHeight: Math.max(32, (viewport.current?.clientHeight || 400) - geometry.headerHeight),
          rowHeights: geometry.rowSizes });
        const mergeInfo = getMergedCellRenderInfo({ table, rows, columns, row, column });
        if (!event.ctrlKey && !event.metaKey && mergeInfo) {
          if (event.key === 'ArrowRight') next.columnIndex = Math.min(columns.length - 1, c + (mergeInfo.colSpan || 1));
          if (event.key === 'ArrowDown') next.rowIndex = Math.min(rows.length - 1, r + (mergeInfo.rowSpan || 1));
        }
      }
      if (!next) return;
      let nextRow = rows[next.rowIndex], nextColumn = columns[next.columnIndex];
      const mergedFocus = getMergedCellFocus({ table, rows, columns, row: nextRow, column: nextColumn });
      if (mergedFocus) {
        nextRow = rows.find((item) => item.id === mergedFocus.anchorRowId) || nextRow;
        nextColumn = columns.find((item) => item.key === mergedFocus.anchorColumnKey) || nextColumn;
      }
      select(nextRow, nextColumn, event.shiftKey && event.key !== 'Tab');
      focusCell(nextRow.id, nextColumn.key);
      return;
    }
    if (editor.keyDown(event)) return;
    if (['Enter', 'F2'].includes(event.key)) { event.preventDefault(); beginEdit(row, column); return; }
  };
  const merge = getSelectionMergeAction(table, selectedCells);
  const structure = h('div', { className: 'aitable-structure-actions' },
    h('button', { type: 'button', disabled: !editor.canWrite || !merge.enabled, title: merge.reason,
      onClick: () => editor.commitOperations([buildMergeOperation(merge)], copy('合并设置', 'Merge cells')) }, merge.action === 'unmerge' ? copy('取消合并', 'Unmerge cells') : copy('合并单元格', 'Merge cells')),
    h('button', { type: 'button', disabled: !editor.canWrite || !range, onClick: () => editor.setMenu({ kind: 'row', ids: [...new Set(selectedCells.map((cell) => cell.rowId))], index: range.rowStart, x: 32, y: 150 }) }, copy('行操作', 'Row actions')),
    h('button', { type: 'button', disabled: !editor.canWrite || !range, onClick: () => editor.setMenu({ kind: 'column', ids: [...new Set(selectedCells.map((cell) => cell.column.id))], index: range.colStart, x: 32, y: 150 }) }, copy('列操作', 'Column actions')));
  return h('section', { className: 'aitable-workbench', 'data-testid': 'aitable-workbench' },
    toolbar && h('div', { className: 'user-formula-bar' },
      h(GridNameBox, { address: range ? `${getColumnLabel(range.colStart)}${range.rowStart + 1}${selectedCells.length > 1 ? `:${getColumnLabel(range.colEnd)}${range.rowEnd + 1}` : ''}` : rows.length && columns.length ? 'A1' : '', tableId, rows: rows.length, columns: columns.length, lang, disabled: busy || Boolean(editing), onSelect: editor.selectRange, onCancel: () => focusCell(anchor?.rowId, anchor?.columnKey), onReload }),
      h('input', { className: 'formula-input', 'aria-label': copy('编辑选中单元格', 'Edit selected cells'), placeholder: copy('选择或双击单元格，输入后按 Enter 生成提案', 'Select a cell, then enter a value to preview changes'), value: formula, disabled: !editor.canWrite || !selectedCells.length,
        onChange: (event) => setFormula(event.target.value), onKeyDown: (event) => { if (event.key === 'Escape') setFormula(selectedCells.length === 1 ? String(selectedCells[0].value ?? '') : ''); if (event.key === 'Enter') { event.preventDefault(); try { const updates = selectedCells.map((cell) => ({ target: { by: 'id', value: cell.rowId }, column_key: cell.columnKey, value: parseValue(cell.column, formula) })); void editor.commitOperations([{ op: 'batch_update', updates }], copy('编辑选区', 'Edit selection')); } catch (error) { fail(error); } } } }),
      h('span', { className: `cell-save-state ${message ? 'pending' : 'idle'}`, role: 'status',
        'data-idle-label': copy('双击编辑 · Enter 预览', 'Double-click to edit · Enter to preview'), title: message || undefined }, message)),
    toolbar && h(GridEditToolbar, { editor, structureActions: structure }),
    h('div', { className: 'grid-viewport aitable-grid-scroll', ref: viewport, onCopy: (event) => void editor.copySelection(false, event), onCut: (event) => void editor.copySelection(true, event), onPaste: (event) => void editor.paste(event) },
      h('table', { className: 'grid spreadsheet-grid aitable-grid', role: 'grid', 'aria-label': table.meta?.name || tableId, 'aria-readonly': !editable,
        style: fixedWidths ? { tableLayout: 'fixed', width: fixedWidths.reduce((sum, width) => sum + width, fixedRowHeaderWidth), minWidth: 0 } : undefined },
        fixedWidths && h('colgroup', null, h('col', { style: { width: fixedRowHeaderWidth } }), ...columns.map((column, index) => h('col', { key: column.id, style: { width: fixedWidths[index] } }))),
        h('thead', null, h('tr', { role: 'row' }, h('th', { className: 'row-header-corner', style: rowHeaderStyle, scope: 'col', 'aria-label': copy('全选', 'Select all'), onClick: () => editor.selectRange({ rowStart: 0, rowEnd: rows.length - 1, colStart: 0, colEnd: columns.length - 1 }) }, '#'),
          ...columns.map((column, index) => h('th', { key: column.id, scope: 'col', role: 'columnheader', 'data-grid-column-header': column.id,
            style: { ...columnWidthStyle(column, index), ...getFrozenCellStyle({ table: freezeTable, ...geometry, columns, columnIndex: index, isHeader: true }) },
            onClick: (event) => { if (!event.target.closest('.grid-resize-handle,button')) editor.selectHeader('column', index, event.shiftKey); }, onContextMenu: (event) => editor.openMenu(event, 'column', index) },
            h('div', { className: 'column-header' }, h('span', { className: 'column-letter' }, getColumnLabel(index)), h('span', { className: 'column-title' }, column.title || column.key), h('button', { type: 'button', className: 'grid-header-menu-button', 'aria-label': `${column.title || column.key} ${copy('列菜单', 'column menu')}`, onClick: (event) => editor.openMenu(event, 'column', index) }, h(WorkbenchIcon, { name: 'more' }))), resizeHandle('column', column, index))))),
        h('tbody', null, ...rows.map((row, r) => h('tr', { key: row.id, role: 'row', style: getRowHeightStyle(resizePreview?.kind === 'row' && resizePreview.id === row.id ? { ...row, format: { ...row.format, heightPx: resizePreview.size } } : row) },
          h('th', { scope: 'row', role: 'rowheader', className: 'row-header-cell', 'data-grid-row-header': row.id, style: { ...rowHeaderStyle, ...getFrozenCellStyle({ table: freezeTable, ...geometry, columns, rows, rowIndex: r, isRowHeader: true }) }, onClick: (event) => { if (!event.target.closest('button')) editor.selectHeader('row', r, event.shiftKey); }, onContextMenu: (event) => editor.openMenu(event, 'row', r) }, h('strong', null, r + 1),
            h('button', { type: 'button', className: 'grid-header-menu-button', 'aria-label': `${copy('第', 'Row ')}${r + 1}${copy('行菜单', ' menu')}`, onClick: (event) => editor.openMenu(event, 'row', r) }, h(WorkbenchIcon, { name: 'more' })), resizeHandle('row', row, r)),
          ...columns.map((column, c) => {
            const displayColumn = getGridCellColumn(row, column), info = getMergedCellRenderInfo({ table, rows, columns, row, column, rowIndex: r, columnIndex: c });
            if (info?.covered) return null;
            const cellRowEnd = r + (info?.rowSpan || 1) - 1, cellColumnEnd = c + (info?.colSpan || 1) - 1;
            const selected = Boolean(range && r <= range.rowEnd && cellRowEnd >= range.rowStart && c <= range.colEnd && cellColumnEnd >= range.colStart);
            const active = anchor?.rowId === row.id && anchor?.columnKey === column.key;
            const isEditing = editing?.row.id === row.id && editing?.column.key === column.key;
            const boolean = ['bool', 'boolean'].includes(column.type);
            const cellStyle = columnWidthStyle(displayColumn, c);
            const frozenStyle = getFrozenCellStyle({ table: freezeTable, ...geometry, columns, rows, columnIndex: c, rowIndex: r });
            return h('td', { key: column.key, role: 'gridcell', rowSpan: info?.rowSpan, colSpan: info?.colSpan, 'data-row-id': row.id, 'data-column-key': column.key,
              tabIndex: active || (!anchor && r === 0 && c === 0) ? 0 : -1, 'aria-selected': selected, 'aria-label': `${column.title || column.key}: ${displayValue(row.cells?.[column.key], labels)}`,
              className: [selected && 'aitable-selected selected-cell-anchor', active && 'aitable-active-cell',
                selected && r <= range.rowStart && cellRowEnd >= range.rowStart && 'aitable-selection-top',
                selected && r <= range.rowEnd && cellRowEnd >= range.rowEnd && 'aitable-selection-bottom',
                selected && c <= range.colStart && cellColumnEnd >= range.colStart && 'aitable-selection-left',
                selected && c <= range.colEnd && cellColumnEnd >= range.colEnd && 'aitable-selection-right',
                fill.contains(r, c) && 'grid-fill-preview', info && 'merged-cell', isEditing && 'editing-cell',
                displayColumn.format?.wrapText ? 'excel-wrap-text-cell' : 'excel-single-line-cell',
                ['number', 'numeric', 'integer', 'float', 'decimal'].includes(String(column.type).toLowerCase()) && 'cell-number'].filter(Boolean).join(' '),
              style: { ...cellStyle, ...frozenStyle, ...(cellStyle?.backgroundColor ? { backgroundColor: cellStyle.backgroundColor } : {}),
                ...((cellStyle?.backgroundColor || frozenStyle?.backgroundColor) ? { '--aitable-cell-background': cellStyle?.backgroundColor || frozenStyle.backgroundColor } : {}) },
              ref: (node) => { const id = key(row.id, column.key); if (node) cells.current.set(id, node); else cells.current.delete(id); },
              onMouseDown: (event) => { if (event.button !== 0 || event.target.closest('input,button,select,a')) return; moved.current = false; drag.current = true; select(row, column, event.shiftKey); },
              onMouseEnter: () => { if (drag.current && !editing) { moved.current = true; setFocus({ rowId: row.id, columnKey: column.key }); } },
              onClick: (event) => { if (moved.current) { moved.current = false; return; } if (!event.target.closest('input,button,select,a')) select(row, column, event.shiftKey); },
              onDoubleClick: () => beginEdit(row, column), onKeyDown: (event) => cellKeyDown(event, row, column, r, c) },
              isEditing ? h('form', { className: 'aitable-cell-editor', onSubmit: (event) => { event.preventDefault(); void save(); }, onKeyDown: (event) => { if (event.key === 'Escape') { event.preventDefault(); setEditing(null); focusCell(row.id, column.key); } } },
                boolean ? h('select', { autoFocus: true, 'aria-label': labels.edit, value: editing.value, disabled: busy, onChange: (event) => setEditing((state) => ({ ...state, value: event.target.value, dirty: true })) }, h('option', { value: '' }, labels.null), h('option', { value: 'true' }, 'true'), h('option', { value: 'false' }, 'false')) : h('input', { autoFocus: true, 'aria-label': labels.edit, value: editing.value, disabled: busy, onChange: (event) => setEditing((state) => ({ ...state, value: event.target.value, dirty: true })) }),
                h('button', { type: 'submit', disabled: busy }, labels.save), h('button', { type: 'button', disabled: busy, onClick: () => void save(null) }, labels.clear), h('button', { type: 'button', disabled: busy, onClick: () => setEditing(null) }, labels.cancel)) : h('div', { className: 'grid-cell-content' }, renderCellValue(table, row, displayColumn, row.cells?.[column.key])),
              selected && h('span', { className: 'aitable-selection-outline', 'aria-hidden': true }),
              editor.canWrite && range?.rowEnd === r && range?.colEnd === c && !info && h('button', { type: 'button', className: 'grid-fill-handle', 'aria-label': copy('拖动填充选区', 'Drag to fill selection'), onMouseDown: (event) => event.stopPropagation(), onPointerDown: fill.start }));
          }))))),
      !rows.length && h('p', null, labels.empty)),
    fill.proposal && h('section', { className: 'grid-fill-confirm', role: 'dialog', 'aria-label': copy('确认填充', 'Confirm fill') }, h('select', { 'aria-label': copy('填充方式', 'Fill mode'), value: fill.proposal.mode, onChange: (event) => fill.setMode(event.target.value) }, h('option', { value: 'copy' }, copy('复制单元格', 'Copy cells')), h('option', { value: 'series' }, copy('数值/日期序列', 'Number/date series'))), h('button', { type: 'button', onClick: fill.confirm, disabled: !editor.canWrite }, copy('确认填充', 'Apply fill')), h('button', { type: 'button', onClick: fill.cancel }, labels.cancel)),
    h(SelectionStatusBar, { cells: selectedCells, range, lang }));
}
