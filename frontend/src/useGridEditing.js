import { isCommittedChange } from "./humanHistory.js";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  buildClearUpdates, buildFillUpdates, buildPasteUpdates, findGridMatches,
  parseClipboardText, replaceGridText, serializeClipboardMatrix,
} from "./gridEditing.js";
import { getExcelValidationFailure } from "./excelValidation.js";
import { isEnvelopeSuccess } from "./appRuntime.js";
import { navigateGrid } from "./gridNavigation.js";
import { getExcelRowIndex, getExcelColumnIndex, getMergedCells } from "./excelTableModel.js";

const editableInput = (target) => Boolean(target?.closest?.("input, textarea, select, [contenteditable=true]"));
const refKey = (rowId, columnKey) => JSON.stringify([rowId, columnKey]);
const MAX_CELLS = 10000;

export function getGridCellColumn(row, column) {
  const override = row?.format?.cellFormats?.[column.key] || {};
  const format = { ...column.format, ...override };
  if (Object.hasOwn(override, "backgroundColor")) delete format.fillPattern;
  return { ...column, format };
}

export default function useGridEditing({
  table, tableId, rows, columns, range, selectionFocus, selectedCells, busy, isReadOnly, lang,
  runTransaction, onUndo, onRedo, canUndo, canRedo, setSelectionAnchor, setSelectionFocus, focusCell,
  setError, setStatus, editing, formulaDirty, view, setView, gridViewport,
}) {
  const copy = (zh, en) => lang === "zh" ? zh : en;
  const [menu, setMenu] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [findOpen, setFindOpen] = useState(false);
  const [viewOpen, setViewOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [replacement, setReplacement] = useState("");
  const [caseSensitive, setCaseSensitive] = useState(false);
  const [wholeCell, setWholeCell] = useState(false);
  const [matchIndex, setMatchIndex] = useState(-1);
  const [message, setMessage] = useState("");
  const [working, setWorking] = useState(false);
  const cutRef = useRef(null);
  const lock = useRef(false);
  const tableScope = useRef(tableId);
  tableScope.current = tableId;
  const liveState = useRef(null);
  liveState.current = { tableId, version: table?.version, range: JSON.stringify(range), canWrite: !busy && !working && !isReadOnly && !editing && !formulaDirty };
  const canWrite = !busy && !working && !isReadOnly && !editing && !formulaDirty;
  const matches = useMemo(() => findGridMatches({ rows, columns, query, caseSensitive, wholeCell }),
    [rows, columns, query, caseSensitive, wholeCell]);

  useEffect(() => {
    cutRef.current = null;
    setMenu(null); setDialog(null); setMessage(""); setFindOpen(false); setQuery("");
    setMatchIndex(-1); setViewOpen(false);
  }, [tableId]);
  useEffect(() => { setMatchIndex(-1); }, [query, caseSensitive, wholeCell]);
  useEffect(() => {
    setSelectionAnchor(null); setSelectionFocus(null); setMenu(null); setMatchIndex(-1);
  }, [view, setSelectionAnchor, setSelectionFocus]);
  useEffect(() => {
    if (!menu) return undefined;
    const close = (event) => {
      if (event.type === "keydown" && event.key !== "Escape") return;
      if (!event.target.closest?.(".grid-context-menu")) setMenu(null);
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("pointerdown", close); document.removeEventListener("keydown", close); };
  }, [menu]);

  function fail(error) {
    const text = error instanceof Error ? error.message : String(error);
    setMessage(text); setError(text);
    return false;
  }

  function checkSelection() {
    if (!range || !selectedCells.length) throw new Error(copy("请先选择单元格。", "Select cells first."));
    if (selectedCells.length > MAX_CELLS) throw new Error(copy("单次最多操作 10,000 个单元格，请缩小选区。", "Select at most 10,000 cells per operation."));
  }

  function assertUnmerged(updates) {
    const keys = new Set(updates.map((u) => refKey(u.target.value, u.column_key)));
    const merges = getMergedCells(table);
    for (const merge of merges) {
      const columnKeys = merge.columnKeys || (merge.columnIds || []).map((id) => columns.find((c) => c.id === id)?.key);
      const rowIds = merge.rowIds || [];
      if (rowIds.some((id) => columnKeys.some((key) => keys.has(refKey(id, key))))) {
        throw new Error(copy("选区包含合并单元格，请先取消合并再批量编辑。", "Unmerge the affected cells before bulk editing."));
      }
      // Imported merges can use source coordinates instead of IDs.
      if (!rowIds.length && (merge.startRow != null || merge.minRow != null)) {
        const r1 = Number(merge.startRow ?? merge.minRow), r2 = Number(merge.endRow ?? merge.maxRow ?? r1);
        const c1 = Number(merge.startCol ?? merge.minCol), c2 = Number(merge.endCol ?? merge.maxCol ?? c1);
        if (updates.some((u) => {
          const row = rows.find((r) => r.id === u.target.value), col = columns.find((c) => c.key === u.column_key);
          const ri = getExcelRowIndex(table, row, table.rows.indexOf(row)), ci = getExcelColumnIndex(table, col, columns.indexOf(col));
          return ri >= r1 && ri <= r2 && ci >= c1 && ci <= c2;
        })) throw new Error(copy("请先取消合并再批量编辑。", "Unmerge cells before bulk editing."));
      }
    }
  }

  async function commit(ops, label) {
    if (!canWrite || lock.current) return fail(copy("请先完成当前编辑，并确认你拥有编辑权。", "Finish the current edit and acquire editing access first."));
    lock.current = true; setWorking(true); setMenu(null); setMessage("");
    const scope = tableId;
    try {
      const response = await runTransaction(ops, { userIntent: label });
      if (tableScope.current !== scope) return false;
      if (!isCommittedChange(response)) return fail(response?.message || copy("保存失败，未显示为已保存。", "Could not save this change."));
      cutRef.current = null;
      setMessage(copy("已保存，可撤销。", "Saved. You can undo this change."));
      setStatus(label); setDialog(null);
      return true;
    } catch (error) { return tableScope.current === scope ? fail(error) : false; }
    finally { lock.current = false; setWorking(false); }
  }

  async function writeUpdates(updates, label) {
    if (!updates.length) { setMessage(copy("没有需要修改的单元格。", "No cells to change.")); return false; }
    try {
      if (updates.length > MAX_CELLS) throw new Error(copy("单次最多修改 10,000 个单元格。", "Change at most 10,000 cells at a time."));
      assertUnmerged(updates);
      for (const update of updates) {
        const row = table.rows.find((item) => item.id === update.target.value);
        const column = columns.find((item) => item.key === update.column_key);
        if (!row || !column) throw new Error(copy("目标已变化，请重新选择。", "The target changed. Select it again."));
        if (column.expr || column.type === "formula") throw new Error(copy("计算列不能直接批量修改。", "Calculated columns cannot be edited directly."));
        const failure = getExcelValidationFailure([{
          row, column, rowId: row.id, columnKey: column.key,
          rowIndex: table.rows.indexOf(row), columnIndex: columns.indexOf(column),
        }], table, update.value ?? "");
        if (failure) throw new Error(failure);
      }
      return await commit([{ op: "batch_update", updates }], label);
    } catch (error) { return fail(error); }
  }

  function selectRange(next) {
    if (!rows.length || !columns.length || editing || formulaDirty || busy ||
        !rows[next.rowStart] || !rows[next.rowEnd] || !columns[next.colStart] || !columns[next.colEnd]) return false;
    const start = { rowId: rows[next.rowStart].id, columnKey: columns[next.colStart].key };
    setSelectionAnchor(start);
    setSelectionFocus({ rowId: rows[next.rowEnd].id, columnKey: columns[next.colEnd].key });
    focusCell(start.rowId, start.columnKey);
    return true;
  }
  function selectHeader(kind, index, extend = false) {
    if (!rows.length || !columns.length) return;
    selectRange(kind === "row" ? {
      rowStart: extend && range ? Math.min(index, range.rowStart) : index,
      rowEnd: extend && range ? Math.max(index, range.rowEnd) : index,
      colStart: 0, colEnd: columns.length - 1,
    } : {
      rowStart: 0, rowEnd: rows.length - 1,
      colStart: extend && range ? Math.min(index, range.colStart) : index,
      colEnd: extend && range ? Math.max(index, range.colEnd) : index,
    });
  }
  function openMenu(event, kind, index) {
    event.preventDefault();
    if (editing || formulaDirty) return;
    let ids;
    if (kind === "row") {
      const selected = range && index >= range.rowStart && index <= range.rowEnd && range.colStart === 0 && range.colEnd === columns.length - 1;
      ids = selected ? rows.slice(range.rowStart, range.rowEnd + 1).map((r) => r.id) : [rows[index].id];
      if (!selected) selectHeader(kind, index);
    } else {
      const selected = range && index >= range.colStart && index <= range.colEnd && range.rowStart === 0 && range.rowEnd === rows.length - 1;
      ids = selected ? columns.slice(range.colStart, range.colEnd + 1).map((c) => c.id) : [columns[index].id];
      if (!selected) selectHeader(kind, index);
    }
    const rect = event.currentTarget.getBoundingClientRect();
    setMenu({ kind, ids, index, x: Math.max(8, Math.min(event.clientX || rect.left, window.innerWidth - 240)), y: Math.max(8, Math.min(event.clientY || rect.bottom, window.innerHeight - 380)) });
  }

  function clipboardSelection() {
    checkSelection();
    const updates = buildClearUpdates({ rows, columns, range });
    assertUnmerged(updates);
    return rows.slice(range.rowStart, range.rowEnd + 1).map((row) =>
      columns.slice(range.colStart, range.colEnd + 1).map((column) => row.cells?.[column.key] ?? ""));
  }
  async function copySelection(cut = false, event = null) {
    if (event && editableInput(event.target)) return;
    if (!selectedCells.length) return;
    if (cut && !canWrite) { event?.preventDefault(); fail(copy("当前不能剪切。", "Cut is unavailable while read-only or editing.")); return; }
    try {
      const text = serializeClipboardMatrix(clipboardSelection());
      if (event) { event.preventDefault(); event.clipboardData.setData("text/plain", text); }
      else {
        const scope = tableId, version = table.version;
        await navigator.clipboard.writeText(text);
        if (scope !== tableScope.current || version !== liveState.current.version) return;
      }
      cutRef.current = cut ? { text, tableId, version: table.version, source: buildClearUpdates({ rows, columns, range }) } : null;
      setMessage(cut ? copy("已剪切，粘贴成功后才会清空原位置。", "Cut. Source cells clear only after a successful paste.") : copy("已复制选区。", "Selection copied."));
      setMenu(null);
    } catch (error) { fail(copy("无法复制选区：", "Could not copy selection: ") + error.message); }
  }
  async function pasteText(text) {
    try {
      checkSelection();
      const updates = buildPasteUpdates({ matrix: parseClipboardText(text), rows, columns, range });
      const cut = cutRef.current;
      if (cut && cut.text === text) {
        if (cut.tableId !== tableId || cut.version !== table.version) throw new Error(copy("剪切后表格已变化，请重新剪切。", "The table changed after cutting. Cut again."));
        if (updates.length !== cut.source.length) throw new Error(copy("剪切粘贴需要相同大小的区域，请只选择目标左上角。", "A cut range must keep its size. Select only the destination's top-left cell."));
        const targets = new Set(updates.map((u) => refKey(u.target.value, u.column_key)));
        updates.unshift(...cut.source.filter((u) => !targets.has(refKey(u.target.value, u.column_key))));
      }
      await writeUpdates(updates, copy("粘贴单元格", "Paste cells"));
    } catch (error) { fail(error); }
  }
  async function paste(event = null) {
    if (event && editableInput(event.target)) return;
    event?.preventDefault();
    if (!canWrite) return fail(copy("当前不能粘贴，请先完成编辑并取得编辑权。", "Finish editing and acquire editing access before pasting."));
    if (event) {
      if (!Array.from(event.clipboardData.types).includes("text/plain")) return fail(copy("剪贴板没有可粘贴的表格文本。", "The clipboard contains no table text."));
      return pasteText(event.clipboardData.getData("text/plain"));
    }
    const snapshot = { ...liveState.current };
    try {
      const text = await navigator.clipboard.readText();
      if (!text) return fail(copy("剪贴板没有文本；清空单元格请使用“清空选区”。", "Clipboard is empty. Use Clear cells to remove values."));
      if (snapshot.tableId !== liveState.current.tableId || snapshot.version !== liveState.current.version || snapshot.range !== liveState.current.range || !liveState.current.canWrite) return fail(copy("表格或选区已变化，请重新粘贴。", "Table or selection changed. Paste again."));
      return pasteText(text);
    } catch { return fail(copy("浏览器未允许读取剪贴板，请选中单元格后按 Ctrl+V。", "Clipboard access was denied. Select a cell and press Ctrl+V.")); }
  }
  function clear() {
    try { checkSelection(); return writeUpdates(buildClearUpdates({ rows, columns, range }), copy("清空选区", "Clear cells")); }
    catch (error) { return fail(error); }
  }
  function fill(direction) {
    try { checkSelection(); assertUnmerged(buildClearUpdates({ rows, columns, range })); return writeUpdates(buildFillUpdates({ rows, columns, range, direction }), copy("填充选区", "Fill selection")); }
    catch (error) { return fail(error); }
  }
  function format(patch) {
    try {
      checkSelection();
      return commit([{ op: "format_cells", cells: selectedCells.map((cell) => ({ row_id: cell.rowId, column_key: cell.columnKey })), format: patch }], copy("设置单元格格式", "Format cells"));
    } catch (error) { return fail(error); }
  }

  function findNext(step = 1) {
    if (!matches.length || editing || formulaDirty) return;
    const next = matchIndex < 0 ? (step < 0 ? matches.length - 1 : 0) : (matchIndex + step + matches.length) % matches.length;
    const match = matches[next]; setMatchIndex(next);
    setSelectionAnchor({ rowId: match.rowId, columnKey: match.columnKey });
    setSelectionFocus({ rowId: match.rowId, columnKey: match.columnKey });
    focusCell(match.rowId, match.columnKey);
  }
  function replace(all) {
    const targets = all ? matches : matches.filter((match) => selectedCells.length === 1 && match.rowId === selectedCells[0].rowId && match.columnKey === selectedCells[0].columnKey);
    return writeUpdates(targets.map((match) => ({
      target: { by: "id", value: match.rowId }, column_key: match.columnKey,
      value: replaceGridText(match.value, query, replacement, { caseSensitive, wholeCell }),
    })), copy(all ? "替换全部匹配项" : "替换当前匹配项", all ? "Replace all matches" : "Replace current match"));
  }

  function structure(action) {
    if (!menu || !canWrite) return;
    const { kind, ids, index } = menu;
    const items = kind === "row" ? rows : columns;
    const selected = items.filter((item) => ids.includes(item.id));
    if (action === "rename") { setDialog({ action, title: columns[index].title || columns[index].key, columnId: columns[index].id }); setMenu(null); return; }
    if (action === "delete") {
      if (kind === "column" && ids.length >= table.columns.length) return fail(copy("至少保留一列。", "Keep at least one column."));
      setDialog({ action, kind, ids }); setMenu(null); return;
    }
    const ops = [];
    if (action === "before" || action === "after") {
      for (let n = 0; n < ids.length; n += 1) {
        const target = { by: "id", value: action === "before" ? selected[0].id : selected.at(-1).id };
        ops.push(kind === "row" ? { op: "add_row", cells: {}, [action]: target } : {
          op: "add_column", [action]: target,
          column: { id: `col_${crypto.randomUUID()}`, key: `field_${crypto.randomUUID().replaceAll("-", "")}`, title: copy("新列", "New column"), type: "text" },
        });
      }
    } else if (action === "duplicate" && kind === "row") {
      let previous = selected.at(-1).id;
      for (const row of selected) {
        const rowId = `row_${crypto.randomUUID()}`;
        ops.push({ op: "add_row", row_id: rowId, cells: { ...row.cells }, ...(row.format ? { format: row.format } : {}), after: { by: "id", value: previous } });
        previous = rowId;
      }
    } else if (action === "previous" || action === "next") {
      const adjacent = items[items.indexOf(action === "previous" ? selected[0] : selected.at(-1)) + (action === "previous" ? -1 : 1)];
      if (!adjacent) return;
      for (const item of action === "previous" ? selected : [...selected].reverse()) {
        ops.push({ op: kind === "row" ? "move_row" : "move_column", target: { by: "id", value: item.id }, [action === "previous" ? "before" : "after"]: { by: "id", value: adjacent.id } });
      }
    }
    if (ops.length) void commit(ops, copy("调整行列结构", "Change rows or columns"));
  }
  function confirmDialog() {
    if (!dialog) return;
    if (dialog.action === "rename") {
      if (!dialog.title.trim()) return fail(copy("列名称不能为空。", "Column name cannot be empty."));
      return commit([{ op: "rename_column", target: { by: "id", value: dialog.columnId }, title: dialog.title.trim() }], copy("重命名列", "Rename column"));
    }
    return commit(dialog.ids.map((id) => ({ op: dialog.kind === "row" ? "delete_row" : "delete_column", target: { by: "id", value: id } })), copy("删除选中行列", "Delete selected rows or columns"));
  }
  function keyDown(event) {
    if (event.isComposing || event.nativeEvent?.isComposing || event.keyCode === 229 || editableInput(event.target) || editing || formulaDirty) return false;
    const mod = event.ctrlKey || event.metaKey;
    const key = event.key.toLowerCase();
    if (mod && key === "f") { event.preventDefault(); setFindOpen(true); return true; }
    if (mod && key === "a") {
      event.preventDefault(); selectRange({ rowStart: 0, rowEnd: rows.length - 1, colStart: 0, colEnd: columns.length - 1 }); return true;
    }
    if (mod && key === "z" && !event.shiftKey) { event.preventDefault(); if (canWrite && canUndo) void onUndo(); return true; }
    if (mod && ((key === "z" && event.shiftKey) || key === "y")) { event.preventDefault(); if (canWrite && canRedo) void onRedo(); return true; }
    if (mod && (key === "d" || key === "r")) { event.preventDefault(); if (canWrite) void fill(key === "d" ? "down" : "right"); return true; }
    if (event.key === "Delete" || event.key === "Backspace") { event.preventDefault(); if (canWrite) void clear(); return true; }
    if (range && ((mod && event.key.startsWith("Arrow")) || ["Home", "End", "PageUp", "PageDown"].includes(event.key) || (event.shiftKey && event.key.startsWith("Arrow")))) {
      event.preventDefault();
      if (busy || working) return true;
      const last = selectedCells.find((cell) => cell.rowId === selectionFocus?.rowId && cell.columnKey === selectionFocus?.columnKey) || selectedCells.at(-1);
      if (!last) return true;
      const viewport = gridViewport?.current;
      const rowHeights = event.key.startsWith("Page") ? rows.map((row) => viewport?.querySelector(`[data-grid-row-header="${CSS.escape(row.id)}"]`)?.getBoundingClientRect().height || Number(row.format?.heightPx) || 41) : [];
      const next = navigateGrid({ rows, columns, rowIndex: last.rowIndex, columnIndex: last.columnIndex, key: event.key, modifier: mod,
        pageHeight: Math.max(32, (viewport?.clientHeight || 400) - 41), rowHeights });
      if (!next) return true;
      const cell = { rowId: rows[next.rowIndex].id, columnKey: columns[next.columnIndex].key };
      if (!event.shiftKey) setSelectionAnchor(cell);
      setSelectionFocus(cell); focusCell(cell.rowId, cell.columnKey); return true;
    }
    return false;
  }

  return { copy, canWrite, working, message, menu, setMenu, dialog, setDialog, confirmDialog,
    findOpen, setFindOpen, viewOpen, setViewOpen, query, setQuery, replacement, setReplacement,
    caseSensitive, setCaseSensitive, wholeCell, setWholeCell, matches, matchIndex, findNext, replace,
    selectRange, selectHeader, openMenu, copySelection, paste, clear, fill, format, structure, keyDown,
    appendRow: () => commit([{ op: "add_row", cells: {} }], copy("新增空白行", "Add blank row")),
    view, setView, columns, selectedCells, range, canChangeView: !busy && !working && !editing && !formulaDirty,
    applyDragFill: async (updates, source) => { try { assertUnmerged(buildClearUpdates({ rows, columns, range: source })); return await writeUpdates(updates, copy("拖动填充", "Drag fill")); } catch (error) { return fail(error); } }, reportFailure: fail, commitOperations: commit,
    hasMerges: getMergedCells(table).length > 0, undo: onUndo, redo: onRedo, canUndo, canRedo,
  };
}
