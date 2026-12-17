import { useMemo } from "react";
import { summarizeSelection, formatSelectionNumber } from "./selectionStatistics.js";
import { getColumnLabel } from "./tableInteraction.js";

export default function SelectionStatusBar({ cells, range, lang }) {
  const stats = useMemo(() => summarizeSelection(cells), [cells]);
  const zh = lang === "zh";
  const address = range ? `${getColumnLabel(range.colStart)}${range.rowStart + 1}:${getColumnLabel(range.colEnd)}${range.rowEnd + 1}` : "";
  return <div className="user-selection-status" role="status" data-testid="selection-statistics" title={zh ? "统计每个底层已选单元格一次，包括合并区域的底层值。仅有限数值计入合计和平均值。" : "Counts each underlying selected cell once, including merged cells. Only finite numbers enter sum and average."}>
    {!stats.cellCount ? (zh ? "选择单元格开始编辑" : "Select a cell to edit") : <>
      <span>{address} · {zh ? `已选 ${stats.cellCount} 格` : `${stats.cellCount} cells selected`}</span>
      <span>{zh ? "合计" : "Sum"}: {formatSelectionNumber(stats.sum, lang)}</span>
      <span>{zh ? "平均值" : "Average"}: {formatSelectionNumber(stats.average, lang)}</span>
      <span>{zh ? "数值数量" : "Numbers"}: {stats.numericCount}</span>
      <span>{zh ? "非空数量" : "Nonempty"}: {stats.nonEmptyCount}</span>
    </>}
  </div>;
}
