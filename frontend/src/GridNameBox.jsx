import { useEffect, useState, useId } from "react";
import { parseGridAddress } from "./gridNavigation.js";

export default function GridNameBox({ address, tableId, rows, columns, disabled, onSelect, onCancel, onReload, lang }) {
  const [draft, setDraft] = useState(address);
  const [error, setError] = useState("");
  const errorId = useId();
  const zh = lang === "zh";
  useEffect(() => { setDraft(address); setError(""); }, [address, tableId]);
  return <div className="grid-name-box">
    <input className="name-box" aria-label={zh ? "定位单元格或区域" : "Go to cell or range"} aria-invalid={Boolean(error)} aria-describedby={error ? errorId : undefined}
      title={zh ? "输入 A1、AA20 或 A1:C10，按 Enter 定位；Esc 取消。地址按当前可见视图解释。" : "Enter A1, AA20 or A1:C10; Enter to select, Escape to cancel. Addresses refer to the visible view."}
      disabled={disabled} value={draft} onFocus={(event) => event.target.select()} onChange={(event) => { setDraft(event.target.value); setError(""); }}
      onKeyDown={(event) => {
        if (event.nativeEvent.isComposing || event.keyCode === 229) return;
        if (event.key === "Escape") { event.preventDefault(); setDraft(address); setError(""); onCancel?.(); }
        if (event.key !== "Enter") return;
        event.preventDefault();
        try {
          const range = parseGridAddress(draft);
          if (range.rowEnd >= rows || range.colEnd >= columns) throw new Error("out_of_range");
          if (onSelect(range) === false) return;
          setError("");
        } catch (failure) {
          setError(failure.message === "out_of_range" ? (zh ? `地址超出当前可见的 ${rows} 行、${columns} 列；请检查筛选条件或加载状态。` : `Address is outside the ${rows} visible rows and ${columns} columns. Check filters or loading state.`) : (zh ? "请输入有效地址，例如 A1 或 A1:C10。" : "Enter an address such as A1 or A1:C10."));
        }
      }} />
    {error && <span id={errorId} role="alert" className="grid-address-error">{error}{onReload && <button type="button" onClick={onReload}>{zh ? "重新加载当前表格" : "Reload current table"}</button>}</span>}
  </div>;
}
