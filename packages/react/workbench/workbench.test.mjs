import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import { JSDOM } from "jsdom";
import postcss from "postcss";
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import {
  applyGridView, buildDragFillUpdates, buildPasteUpdates, fillDestination,
  getColumnWidthStyle, getGridCellColumn, getMergedCellRenderInfo,
  parseClipboardText, serializeClipboardMatrix, summarizeSelection, useGridEditing,
} from "./index.js";

const dom = new JSDOM("<!doctype html><html><body></body></html>", { url: "https://customer.example" });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const noop = () => {};
const columns = [{ id: "col_price", key: "price", type: "number", title: "Price" }];
const rows = [
  { id: "order-203", cells: { price: 10 } },
  { id: "order-101", cells: { price: 20 } },
  { id: "order-102", cells: { price: 30 } },
];

test("extracted clipboard and view helpers retain stable row identities", () => {
  const matrix = [["item\tname", "line\nbreak", 'say "yes"']];
  assert.deepEqual(parseClipboardText(serializeClipboardMatrix(matrix)), matrix);
  const sorted = applyGridView(rows, { sorts: [{ columnKey: "price", direction: "desc" }] });
  const updates = buildPasteUpdates({
    matrix: [["77"]], rows: sorted, columns,
    range: { rowStart: 0, rowEnd: 0, colStart: 0, colEnd: 0 },
  });
  assert.deepEqual(updates, [{ target: { by: "id", value: "order-102" }, column_key: "price", value: 77 }]);
  assert.equal(rows[2].cells.price, 30);
});

for (const input of ["9007199254740993", "0.1234567890123456789"]) {
  test(`numeric paste rejects precision loss for ${input}`, () => {
    assert.throws(() => buildPasteUpdates({
      matrix: [[input]], rows, columns,
      range: { rowStart: 0, rowEnd: 0, colStart: 0, colEnd: 0 },
    }), /precision|range|number/i);
    assert.equal(rows[0].cells.price, 10, "invalid clipboard text cannot mutate the source table");
  });
}

test("numeric paste retains safe integer boundaries, exact decimal text and scientific notation", () => {
  for (const [input, expected] of [["9007199254740991", 9007199254740991], ["-9007199254740991", -9007199254740991], ["0.125", 0.125], ["00012.5000", 12.5], ["1.25e2", 125], ["1e-7", 0.0000001]]) {
    const updates = buildPasteUpdates({ matrix: [[input]], rows, columns,
      range: { rowStart: 0, rowEnd: 0, colStart: 0, colEnd: 0 } });
    assert.equal(updates[0].value, expected);
  }
  const textColumns = [{ id: "col_text", key: "text", title: "Exact identifier", type: "text" }];
  const textRows = [{ id: "r1", cells: { text: "" } }, { id: "r2", cells: { text: "" } }];
  assert.deepEqual(buildPasteUpdates({ matrix: [["9007199254740993"], ["0.1234567890123456789"]], rows: textRows, columns: textColumns,
    range: { rowStart: 0, rowEnd: 0, colStart: 0, colEnd: 0 } }).map((update) => update.value), ["9007199254740993", "0.1234567890123456789"]);
});

test("extracted drag fill extrapolates a numeric series upwards", () => {
  const source = { rowStart: 1, rowEnd: 2, colStart: 0, colEnd: 0 };
  const destination = fillDestination(source, 0, 0);
  assert.deepEqual(buildDragFillUpdates({ rows, columns, source, destination, mode: "series" }), [
    { target: { by: "id", value: "order-203" }, column_key: "price", value: 10 },
  ]);
  assert.equal(fillDestination(source, 0, 1), null);
});

test("drag fill rejects series extrapolation beyond the safe integer range", () => {
  const seriesRows = [
    { id: "seed-first", cells: { price: 9007199254740989 } },
    { id: "seed-second", cells: { price: 9007199254740991 } },
    { id: "destination", cells: { price: null } },
  ];
  const source = { rowStart: 0, rowEnd: 1, colStart: 0, colEnd: 0 };
  const destination = fillDestination(source, 2, 0);
  assert.throws(() => buildDragFillUpdates({ rows: seriesRows, columns, source, destination, mode: "series" }), /precision|range|number/i);
  assert.equal(seriesRows[2].cells.price, null);
});

test("drag fill still extrapolates a safe numeric series downwards", () => {
  const seriesRows = [{ id: "seed-first", cells: { price: 1 } }, { id: "seed-second", cells: { price: 3 } }, { id: "destination", cells: { price: null } }];
  const source = { rowStart: 0, rowEnd: 1, colStart: 0, colEnd: 0 };
  const destination = fillDestination(source, 2, 0);
  assert.deepEqual(buildDragFillUpdates({ rows: seriesRows, columns, source, destination, mode: "series" }), [
    { target: { by: "id", value: "destination" }, column_key: "price", value: 5 },
  ]);
});

test("extracted style, merge and statistics helpers preserve original presentation", () => {
  const styledRow = { ...rows[0], format: { cellFormats: { price: { fontWeight: "normal", backgroundColor: "#ff0000" } } } };
  const column = { ...columns[0], format: { fontWeight: "bold", widthPx: 180 } };
  const style = getColumnWidthStyle(getGridCellColumn(styledRow, column));
  assert.equal(style.width, "180px");
  assert.equal(style.fontWeight, "400");
  assert.equal(style.backgroundColor, "#ff0000");
  const table = { rows, columns, merges: [{ id: "merge-1", rowIds: [rows[0].id, rows[1].id], columnIds: [columns[0].id] }] };
  assert.deepEqual(getMergedCellRenderInfo({ table, rows, columns, row: rows[0], column: columns[0] }), { rowSpan: 2, colSpan: 1 });
  assert.equal(getMergedCellRenderInfo({ table, rows, columns, row: rows[1], column: columns[0] }).covered, true);
  const cells = rows.map((row) => ({ rowId: row.id, columnKey: "price", value: row.cells.price, row, column }));
  assert.deepEqual(summarizeSelection([...cells, cells[0]]), { cellCount: 3, nonEmptyCount: 3, numericCount: 3, sum: 60, average: 20 });
});

async function withEditor(runTransaction, callback) {
  let editor;
  const errors = [], statuses = [];
  const table = { id: "orders", version: 7, columns, rows };
  const view = { filters: [], sorts: [], filterJoin: "and" };
  const range = { rowStart: 0, rowEnd: 0, colStart: 0, colEnd: 0 };
  const selectedCells = [{ rowId: rows[0].id, columnKey: "price", row: rows[0], column: columns[0], value: 10, rowIndex: 0, columnIndex: 0 }];
  function Harness() {
    editor = useGridEditing({
      table, tableId: "orders", rows, columns, range, selectedCells,
      selectionFocus: { rowId: rows[0].id, columnKey: "price" },
      busy: false, isReadOnly: false, lang: "en", runTransaction,
      onUndo: noop, onRedo: noop, canUndo: false, canRedo: false,
      setSelectionAnchor: noop, setSelectionFocus: noop, focusCell: noop,
      setError: (message) => errors.push(message), setStatus: (message) => statuses.push(message),
      editing: false, formulaDirty: false, view, setView: noop,
      gridViewport: { current: null },
    });
    return null;
  }
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  await act(async () => root.render(React.createElement(Harness)));
  try { await callback(() => editor, errors, statuses); }
  finally { await act(async () => root.unmount()); container.remove(); }
}

test("staged edits close dialogs without claiming to save or mutating table values", async () => {
  const calls = [];
  await withEditor(async (ops) => { calls.push(ops); return { ok: true, staged: true }; }, async (getEditor, errors, statuses) => {
    await act(async () => getEditor().setDialog({ action: "rename", columnId: "col_price", title: "Quote" }));
    let accepted;
    await act(async () => { accepted = await getEditor().confirmDialog(); });
    assert.equal(accepted, true);
    assert.equal(getEditor().dialog, null);
    assert.equal(getEditor().working, false);
    assert.equal(getEditor().canWrite, true);
    assert.match(getEditor().message, /proposal ready.*Confirm it to save/);
    assert.doesNotMatch(getEditor().message, /Saved\./);
    assert.equal(statuses.at(-1), getEditor().message);
    assert.deepEqual(errors, []);
    assert.deepEqual(calls, [[{ op: "rename_column", target: { by: "id", value: "col_price" }, title: "Quote" }]]);
    assert.equal(columns[0].title, "Price");
    assert.equal(rows[0].cells.price, 10);
  });
});

test("a generic successful response still cannot masquerade as a staged or committed edit", async () => {
  await withEditor(async () => ({ ok: true }), async (getEditor, errors) => {
    let accepted;
    await act(async () => { accepted = await getEditor().format({ fontWeight: "bold" }); });
    assert.equal(accepted, false);
    assert.equal(getEditor().working, false);
    assert.match(errors.at(-1), /Could not save/);
  });
});

test("extracted CSS rules cannot affect elements outside component roots", async () => {
  const css = postcss.parse(await readFile(new URL("./workbench.css", import.meta.url), "utf8"));
  let rules = 0;
  css.walkRules((rule) => {
    for (const selector of postcss.list.comma(rule.selector)) {
      assert.ok(selector.startsWith(":is(.aitable-root, .aitable-surface) "), selector);
      assert.doesNotMatch(selector, /(?:^|\s)(?:body|html)(?:\b|[.#])/);
    }
    rules += 1;
  });
  assert.ok(rules > 100);
});
