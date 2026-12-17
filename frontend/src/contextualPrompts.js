export function contextualPrompts({ table, selectedCells = [], lang, readOnly, unavailable }) {
  const zh = lang === "zh", copy = (cn, en) => zh ? cn : en;
  if (unavailable) return [copy("AI 暂不可用，请检查连接设置；可继续人工编辑", "AI is unavailable. Check connection settings; manual editing is available")];
  const columns = (table?.columns || []).filter((column) => !column.format?.hidden);
  if (!columns.length) return [copy("说明如何创建我的第一张表格", "Explain how to create my first table")];
  const safeName = (value) => String(value || "").replace(/[\r\n\x00-\x1f]/g, " ").slice(0, 60);
  const first = safeName(columns[0].title || columns[0].key), numeric = columns.find((column) => column.type === "number");
  if (Array.isArray(table?.rows) && table.rows.length === 0) return [copy(`说明“${first}”等字段的用途`, `Explain fields such as “${first}”`), copy(readOnly ? "说明如何向表格所有者申请编辑权" : "新增第一条记录，先给出变更预览", readOnly ? "Explain how to request editing access" : "Preview adding the first record")];
  const prompts = [copy(`总结当前表格的字段（例如“${first}”）及用途`, `Explain the fields in this table, including “${first}”`)];
  if (selectedCells.length) prompts.push(copy(`解释选中 ${selectedCells.length} 个单元格的内容`, `Explain the ${selectedCells.length} selected cells`));
  if (numeric) {
    const name = safeName(numeric.title || numeric.key);
    prompts.push(copy(`分析“${name}”列的数值分布`, `Analyze the distribution of “${name}”`));
  } else prompts.push(copy(`检查“${first}”列中是否有重复内容`, `Check for duplicates in “${first}”`));
  if (!readOnly) prompts.push(copy("为当前表格新增一条空白记录，先给出变更预览", "Preview adding a blank record to this table"));
  return prompts.slice(0, 3);
}
