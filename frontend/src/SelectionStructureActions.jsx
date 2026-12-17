export default function SelectionStructureActions({
  busy,
  copy,
  isReadOnly,
  mergeTitle,
  onInsertRow,
  onMergeSelection,
  selectedBottomRow,
  selectedTopRow,
  selectionMergeAction,
}) {
  const isUnmerge = selectionMergeAction.action === "unmerge";

  return (
    <div className="selection-structure-actions" data-testid="selection-structure-actions">
      <div className="selection-structure-copy">
        <strong>{copy("选区操作", "Selection actions")}</strong>
        <span>
          {selectionMergeAction.enabled
            ? copy(
                "合并只改变显示，所有格子的值都会保留。",
                "Merging changes presentation only and preserves every value.",
              )
            : mergeTitle}
        </span>
      </div>
      <div className="selection-structure-buttons">
        <button
          type="button"
          className={isUnmerge ? "warning-button" : "ghost-button"}
          data-testid="merge-selection-button"
          disabled={busy || isReadOnly || !selectionMergeAction.enabled}
          title={mergeTitle}
          onClick={() => void onMergeSelection()}
        >
          {isUnmerge ? copy("取消合并", "Unmerge cells") : copy("合并单元格", "Merge cells")}
        </button>
        <button
          type="button"
          className="ghost-button"
          data-testid="insert-row-above-button"
          disabled={busy || isReadOnly || !selectedTopRow}
          onClick={() => void onInsertRow("before")}
        >
          {copy("上方插入行", "Insert row above")}
        </button>
        <button
          type="button"
          className="ghost-button"
          data-testid="insert-row-below-button"
          disabled={busy || isReadOnly || !selectedBottomRow}
          onClick={() => void onInsertRow("after")}
        >
          {copy("下方插入行", "Insert row below")}
        </button>
      </div>
    </div>
  );
}
