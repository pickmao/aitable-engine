import { getGridResizeLimits } from "./gridResize.js";


export default function GridResizeHandle({
  copy,
  disabled,
  item,
  kind,
  onKeyDown,
  onPointerDown,
  onAutoFit,
  rowNumber,
  size,
}) {
  const limits = getGridResizeLimits(kind);
  const isColumn = kind === "column";
  const name = item.title || item.key;
  const label = isColumn
    ? copy(`调整 ${name} 列宽`, `Resize ${name} column`)
    : copy(`调整第 ${rowNumber} 行高度`, `Resize row ${rowNumber}`);
  const title = isColumn
    ? copy("拖动调整列宽；双击自适应当前可见数据；方向键微调", "Drag to resize; double-click to fit visible data; arrow keys fine-tune")
    : copy("拖动调整行高；双击自适应当前可见数据；方向键微调", "Drag to resize; double-click to fit visible data; arrow keys fine-tune");

  return (
    <button
      type="button"
      role="separator"
      className={`grid-resize-handle ${isColumn ? "column-resize-handle" : "row-resize-handle"}`}
      data-resize-column-id={isColumn ? item.id : undefined}
      data-resize-row-id={isColumn ? undefined : item.id}
      aria-label={label}
      aria-orientation={isColumn ? "vertical" : "horizontal"}
      aria-valuemin={limits.min}
      aria-valuemax={limits.max}
      aria-valuenow={size}
      disabled={disabled}
      title={title}
      onPointerDown={(event) => onPointerDown(event, kind, item)}
      onKeyDown={(event) => onKeyDown(event, kind, item)}
      onDoubleClick={(event) => { event.preventDefault(); event.stopPropagation(); void onAutoFit?.(kind, [item.id]); }}
    />
  );
}
