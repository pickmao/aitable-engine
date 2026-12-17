import { useEffect, useRef, useState } from "react";
import { buildDragFillUpdates, fillDestination } from "./gridFill.js";
export default function useGridFill({ rows, columns, range, tableId, version, editor, viewport }) {
  const [preview, setPreview] = useState(null), [proposal, setProposal] = useState(null);
  const drag = useRef(null), live = useRef(null);
  live.current = { tableId, version, canWrite: editor.canWrite };
  const cancel = () => { drag.current = null; setPreview(null); setProposal(null); };
  useEffect(() => { cancel(); }, [tableId, version]);
  useEffect(() => {
    const move = (event) => {
      const state = drag.current;
      if (!state) return;
      const cell = document.elementFromPoint(event.clientX, event.clientY)?.closest("td[data-row-id]");
      const ri = rows.findIndex((row) => row.id === cell?.dataset.rowId), ci = columns.findIndex((col) => col.key === cell?.dataset.columnKey);
      state.destination = ri < 0 || ci < 0 ? null : fillDestination(state.source, ri, ci);
      setPreview(state.destination);
      const area = viewport.current, bounds = area?.getBoundingClientRect();
      if (bounds) area.scrollBy({ top: event.clientY > bounds.bottom - 24 ? 24 : event.clientY < bounds.top + 48 ? -24 : 0,
        left: event.clientX > bounds.right - 24 ? 24 : event.clientX < bounds.left + 24 ? -24 : 0 });
    };
    const up = () => {
      const state = drag.current; drag.current = null;
      if (state?.destination && state.tableId === live.current.tableId && state.version === live.current.version && live.current.canWrite) setProposal({ ...state, mode: "copy" });
      else setPreview(null);
    };
    const key = (event) => { if (event.key === "Escape") cancel(); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up); window.addEventListener("pointercancel", cancel); window.addEventListener("keydown", key);
    return () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); window.removeEventListener("pointercancel", cancel); window.removeEventListener("keydown", key); };
  }, [rows, columns, viewport]);
  function start(event) {
    event.preventDefault(); event.stopPropagation();
    if (!editor.canWrite || !range) return;
    cancel(); drag.current = { source: { ...range }, destination: null, tableId, version };
  }
  async function confirm() {
    if (!proposal || proposal.tableId !== tableId || proposal.version !== version || !editor.canWrite) return cancel();
    try {
      const updates = buildDragFillUpdates({ rows, columns, ...proposal });
      const ok = await editor.applyDragFill(updates, proposal.source);
      if (ok) cancel();
    } catch (failure) { editor.reportFailure(failure); }
  }
  return { start, preview, proposal, setMode: (mode) => setProposal((value) => ({ ...value, mode })), confirm, cancel,
    contains: (r, c) => preview && r >= preview.rowStart && r <= preview.rowEnd && c >= preview.colStart && c <= preview.colEnd };
}
