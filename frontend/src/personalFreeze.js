import { useEffect, useState } from "react";
import { getFreezePane } from "./excelGridStyle.js";
export function resolveFreezeBoundary(config, rows, columns) {
  const ri = rows.findIndex((row) => row.id === config?.rowId), ci = columns.findIndex((col) => col.id === config?.columnId);
  return { frozenRows: ri < 0 ? 0 : ri + 1, frozenColumns: ci < 0 ? 0 : ci + 1 };
}
export default function usePersonalFreeze({ scope, table, rows, columns }) {
  const key = `aitable.personal-freeze.v1:${scope}`;
  const [saved, setSaved] = useState({ key: null, config: null });
  useEffect(() => {
    let config = null;
    try { config = JSON.parse(localStorage.getItem(key)); } catch { /* Local persistence may be unavailable. */ }
    if (!config) {
      const imported = getFreezePane(table);
      config = { rowId: rows[(imported?.frozenRows || 0) - 1]?.id || null, columnId: columns[(imported?.frozenColumns || 0) - 1]?.id || null };
    }
    setSaved({ key, config });
  }, [key, table]);
  const config = saved.key === key ? saved.config : null;
  function update(next) {
    setSaved({ key, config: next });
    try { localStorage.setItem(key, JSON.stringify(next)); } catch { /* This view still works for the current page. */ }
  }
  const counts = resolveFreezeBoundary(config, rows, columns);
  return { counts, update: (action, range) => {
    if (action === "clear") update({ rowId: null, columnId: null });
    if (action === "first-row") update({ ...config, rowId: rows[0]?.id || null });
    if (action === "first-column") update({ ...config, columnId: columns[0]?.id || null });
    if (action === "selection" && range) update({ rowId: rows[range.rowStart - 1]?.id || null, columnId: columns[range.colStart - 1]?.id || null });
  } };
}
