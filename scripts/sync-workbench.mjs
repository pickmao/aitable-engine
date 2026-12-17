import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { rolldown } from "rolldown";
import postcss from "postcss";

// Reuse the original workbench without importing the SaaS application entry point.
// The generated files are checked in and published, so package consumers need no
// JSX compiler or access to the playground sources.
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const source = path.join(root, "frontend/src");
const destination = path.join(root, "packages/react/workbench");
const entryId = "\0aitable-workbench-entry";
const runtimeId = "\0aitable-workbench-envelope";
const namedModules = [
  "gridEditing.js", "gridNavigation.js", "gridFill.js", "gridAutoFit.js",
  "gridResize.js", "personalFreeze.js", "selectionStatistics.js", "gridMerge.js",
  "tableInteraction.js", "excelTableModel.js", "excelGridStyle.js",
  "excelCellPresentation.jsx", "excelMergeLookup.js", "excelGridData.jsx",
  "excelValidation.js",
];
const components = {
  useGridEditing: "useGridEditing.js",
  useGridFill: "useGridFill.js",
  usePersonalFreeze: "personalFreeze.js",
  GridEditToolbar: "GridEditToolbar.jsx",
  GridNameBox: "GridNameBox.jsx",
  SelectionStatusBar: "SelectionStatusBar.jsx",
  GridResizeHandle: "GridResizeHandle.jsx",
  WorkbenchIcon: "WorkbenchIcon.jsx",
};
const allowed = new Set([...namedModules, ...Object.values(components), "humanHistory.js"]);
const sourceHashes = {};
sourceHashes["packages/react/values.js"] = createHash("sha256").update((await readFile(path.join(root, "packages/react/values.js"), "utf8")).replaceAll("\r\n", "\n")).digest("hex");

function replaceOnce(code, before, after, label) {
  if (code.split(before).length !== 2) throw new Error(`Original workbench changed: ${label}. Review the extraction before rebuilding.`);
  return code.replace(before, after);
}

function adaptEditing(code) {
  code = replaceOnce(code,
    'useEffect(() => { setMatchIndex(-1); }, [query, caseSensitive, wholeCell]);',
    'useEffect(() => { setMessage(""); cutRef.current = null; }, [tableId, table?.version]);\n  useEffect(() => { setMatchIndex(-1); }, [query, caseSensitive, wholeCell]);',
    "clear staged status after snapshot refresh");
  code = replaceOnce(code,
    'if (!isCommittedChange(response)) return fail(response?.message || copy("保存失败，未显示为已保存。", "Could not save this change."));',
    'const staged = response?.ok === true && response?.staged === true;\n      if (!staged && !isCommittedChange(response)) return fail(response?.message || copy("保存失败，未显示为已保存。", "Could not save this change."));',
    "proposal result guard");
  code = replaceOnce(code,
    'setMessage(copy("已保存，可撤销。", "Saved. You can undo this change."));\n      setStatus(label); setDialog(null);',
    'const outcome = staged ? copy("已生成修改提案，确认后才会保存。", "Change proposal ready. Confirm it to save.") : copy("已保存，可撤销。", "Saved. You can undo this change.");\n      setMessage(outcome);\n      setStatus(staged ? outcome : label); setDialog(null);',
    "proposal status message");
  return code;
}

await mkdir(destination, { recursive: true });
const entry = [
  ...Object.entries(components).map(([name, module]) => `export { default as ${name} } from ${JSON.stringify(`./${module}`)};`),
  'export { getGridCellColumn } from "./useGridEditing.js";',
  ...namedModules.map((module) => `export * from ${JSON.stringify(`./${module}`)};`),
].join("\n");
const bundle = await rolldown({
  cwd: root,
  input: entryId,
  external: (id) => id === "react" || id.startsWith("react/"),
  transform: { jsx: { runtime: "automatic", importSource: "react", development: false } },
  plugins: [{
    name: "aitable-workbench-extraction",
    resolveId(id, importer) {
      if (id === entryId) return entryId;
      if (id === "./appRuntime.js") return runtimeId;
      if (importer === entryId && id.startsWith("./")) return path.join(source, id.slice(2));
      return null;
    },
    async load(id) {
      if (id === entryId) return entry;
      // The original hook has an unused envelope import. Do not let it include
      // the playground runtime, authentication, or its network client.
      if (id === runtimeId) return "export const isEnvelopeSuccess = (response) => response?.code === 0;";
      if (!id.startsWith(source)) return null;
      const name = path.basename(id);
      if (!allowed.has(name)) throw new Error(`Unexpected workbench dependency: ${name}`);
      const original = (await readFile(id, "utf8")).replaceAll("\r\n", "\n");
      sourceHashes[`frontend/src/${name}`] = createHash("sha256").update(original).digest("hex");
      let code = name === "useGridEditing.js" ? adaptEditing(original) : original;
      if (name === "tableInteraction.js") {
        code = 'import { parseValue as parseStrictValue } from "../../packages/react/values.js";\n' + code;
        code = replaceOnce(code, 'if (column.type === "number") {', 'if (["number", "numeric", "integer", "float", "decimal"].includes(String(column.type).toLowerCase())) {', "bulk numeric column types");
        code = replaceOnce(code,
          'const num = Number(value);\n    return Number.isNaN(num) ? value : num;',
          'return parseStrictValue(column, value === null ? null : String(value));',
          "strict bulk number parsing");
      }
      if (name === "gridFill.js") {
        code = 'import { parseValueByColumn } from "./tableInteraction.js";\n' + code;
        code = replaceOnce(code,
          'column_key: columns[c].key, value });',
          'column_key: columns[c].key, value: parseValueByColumn(columns[c], value) });',
          "strict drag fill number parsing");
      }
      if (name === "excelGridData.jsx") {
        // The original renderer references this existing helper without an
        // import. Bind it here to preserve chart metadata rendering in ESM.
        code = 'import { formatChartTypeLabel } from "./excelCellPresentation.jsx";\n' + code;
      }
      return { code, moduleType: name.endsWith(".jsx") ? "jsx" : "js" };
    },
  }],
});
try {
  await bundle.write({
    file: path.join(destination, "index.js"), format: "esm", sourcemap: true,
    banner: "// Generated by scripts/sync-workbench.mjs from the original AITable workbench.\n// Original sources remain unchanged; proposal staging is adapted for the npm integration API.",
  });
} finally { await bundle.close(); }

// Extract only grid/editing rules, retaining their cascade and media queries.
// Every selector gets a component ancestor; no body/root/application styles
// escape into the embedding developer's page.
const relevant = /\.(?:grid(?:\b|-)|spreadsheet-grid\b|column-(?:header|letter|title|resize-handle)\b|row-(?:header|id|resize-handle)[\w-]*\b|cell-(?:number|save-state)\b|selected-cell-anchor\b|direct-cell-input\b|excel-(?:cell|wrap|single|validation|comment|image|chart|pivot)[\w-]*\b|selection-structure[\w-]*\b|user-(?:formula-bar|selection-status)\b|name-box\b|formula-input\b)/;
function scopedSelector(selector) {
  if (!relevant.test(selector) || /\.(?:playground-shell|user-layout)\b/.test(selector)) return null;
  const clean = selector.replace(/\.(?:user-shell|user-sheet-frame|user-table-panel)\b\s*/g, "").trim();
  if (!clean || /(^|\s)(?:html|body)(?:\b|[.#])/.test(clean)) return null;
  return `:is(.aitable-root, .aitable-surface) ${clean}`;
}
function extractNode(node, filename) {
  if (node.type === "rule") {
    const selectors = postcss.list.comma(node.selector).map(scopedSelector).filter(Boolean);
    if (!selectors.length) return null;
    const clone = node.clone({ selector: selectors.join(",\n") });
    // The npm host controls viewport height; full-page workbench dimensions
    // would otherwise override the component's height prop.
    if (selectors.every((selector) => /\.grid-viewport\s*$/.test(selector))) {
      clone.walkDecls(/^(?:min-height|max-height|height)$/, (declaration) => declaration.remove());
    }
    return clone.nodes?.length ? clone : null;
  }
  if (node.type === "atrule" && node.nodes && !node.name.endsWith("keyframes")) {
    const clone = node.clone({ nodes: [] });
    for (const child of node.nodes) { const extracted = extractNode(child, filename); if (extracted) clone.append(extracted); }
    return clone.nodes.length ? clone : null;
  }
  return null;
}
const css = postcss.root();
css.append(postcss.comment({ text: "Generated by scripts/sync-workbench.mjs. Original AITable grid styles, scoped to the npm component." }));
for (const filename of ["styles.css", "userWorkspace.css"]) {
  const original = (await readFile(path.join(source, filename), "utf8")).replaceAll("\r\n", "\n");
  sourceHashes[`frontend/src/${filename}`] = createHash("sha256").update(original).digest("hex");
  const parsed = postcss.parse(original, { from: filename });
  for (const node of parsed.nodes) { const extracted = extractNode(node, filename); if (extracted) css.append(extracted); }
}
await writeFile(path.join(destination, "workbench.css"), css.toString().trim() + "\n");
await writeFile(path.join(destination, "sources.json"), JSON.stringify({
  generator: "scripts/sync-workbench.mjs",
  adaptations: ["Accept explicit staged proposal results without claiming a committed write", "Clear staged status when a new snapshot arrives", "Reuse strict number parsing for bulk edits", "Bind existing chart type label helper", "Scope original grid styles to npm component ancestors"],
  sources: Object.fromEntries(Object.entries(sourceHashes).sort(([a], [b]) => a.localeCompare(b))),
}, null, 2) + "\n");
console.log("Synced original grid modules and scoped styles to packages/react/workbench.");
