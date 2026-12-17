import { useEffect, useId, useRef } from "react";
import { getGridCellColumn } from "./useGridEditing.js";

export default function GridEditToolbar({ editor: e, structureActions }) {
  const { copy, columns, selectedCells, range, view, setView } = e;
  const disabled = !e.canWrite || !selectedCells.length;
  const cell = selectedCells[0];
  const format = cell ? getGridCellColumn(cell.row, cell.column).format : {};
  const menuGroup = useId();
  const toolsRef = useRef(null);
  useEffect(() => {
    const close = (event) => {
      if (event.type === "keydown" && event.key !== "Escape") return;
      toolsRef.current?.querySelectorAll("details[open]").forEach((menu) => {
        if (event.type === "keydown" || !menu.contains(event.target)) {
          menu.open = false;
          if (event.type === "keydown") menu.querySelector("summary")?.focus();
        }
      });
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("pointerdown", close); document.removeEventListener("keydown", close); };
  }, []);
  const panelTrigger = useRef(null);
  const searchRef = useRef(null);
  const viewPanelRef = useRef(null);
  useEffect(() => { if (e.viewOpen) viewPanelRef.current?.querySelector("select,button")?.focus(); }, [e.viewOpen]);
  const dialogRef = useRef(null);
  useEffect(() => { if (e.findOpen) searchRef.current?.focus(); }, [e.findOpen]);
  useEffect(() => { if (e.dialog) dialogRef.current?.querySelector("input,button")?.focus(); }, [e.dialog]);
  const button = (zh, en, action, off = disabled, props = {}) => (
    <button type="button" disabled={off} onClick={(event) => {
      const menu = event.currentTarget.closest("details");
      if (menu) { menu.open = false; menu.querySelector("summary")?.focus(); }
      action();
    }} {...props}>{copy(zh, en)}</button>
  );
  const filterOptions = [
    ["contains", "包含", "Contains"], ["notContains", "不包含", "Does not contain"],
    ["equals", "等于", "Equals"], ["notEquals", "不等于", "Does not equal"],
    ["gt", "大于", "Greater than"], ["gte", "大于等于", "At least"],
    ["lt", "小于", "Less than"], ["lte", "小于等于", "At most"],
    ["empty", "为空", "Is empty"], ["notEmpty", "不为空", "Is not empty"],
  ];
  const changeRule = (collection, index, patch) => setView((current) => ({
    ...current, [collection]: current[collection].map((item, i) => i === index ? { ...item, ...patch } : item),
  }));
  const columnOptions = columns.map((column) => <option key={column.key} value={column.key}>{column.title || column.key}</option>);
  const removeRule = (collection, index) => setView((current) => ({ ...current, [collection]: current[collection].filter((_, i) => i !== index) }));

  return (
    <div ref={toolsRef} className="grid-edit-tools" data-testid="grid-edit-toolbar" onKeyDown={(event) => {
      if (event.key === "Escape" && (e.findOpen || e.viewOpen)) { e.setFindOpen(false); e.setViewOpen(false); panelTrigger.current?.focus(); }
      if (["ArrowDown", "ArrowUp"].includes(event.key) && event.target.closest(".grid-tool-popover, .grid-context-menu")) {
        const menu = event.target.closest(".grid-tool-popover, .grid-context-menu"), items = [...menu.querySelectorAll("button:not(:disabled), select:not(:disabled), input:not(:disabled)")];
        if (event.target.tagName === "SELECT" || event.target.tagName === "INPUT") return;
        event.preventDefault(); items[(items.indexOf(document.activeElement) + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length]?.focus();
      }
    }} onClickCapture={(event) => { if (event.target.closest("button") && !event.target.closest(".grid-tool-panel")) {
      panelTrigger.current = event.target.closest("button");
      const menu = event.target.closest("details"); if (menu) { menu.open = false; menu.querySelector("summary")?.focus(); }
    } }}>
      <div className="grid-edit-toolbar" aria-label={copy("表格编辑工具", "Table editing tools")}>
        <details name={menuGroup} className="grid-tool-disclosure"><summary>{copy("编辑", "Edit")}</summary><div className="grid-tool-popover">
        <div className="grid-tool-group">
          {button("复制", "Copy", () => void e.copySelection(), !selectedCells.length)}
          {button("剪切", "Cut", () => void e.copySelection(true))}
          {button("粘贴", "Paste", () => void e.paste())}
          {button("清空选区", "Clear cells", () => void e.clear())}
          {button("撤销", "Undo", () => void e.undo(), !e.canWrite || !e.canUndo, { title: "Ctrl+Z" })}
          {button("重做", "Redo", () => void e.redo(), !e.canWrite || !e.canRedo, { title: "Ctrl+Shift+Z / Ctrl+Y" })}
        </div>
        <div className="grid-tool-group">
          {button("新增空白行", "Add blank row", () => void e.appendRow(), !e.canWrite)}
          {button("向下填充", "Fill down", () => void e.fill("down"), disabled || range?.rowStart === range?.rowEnd, { title: "Ctrl+D" })}
          {button("向右填充", "Fill right", () => void e.fill("right"), disabled || range?.colStart === range?.colEnd, { title: "Ctrl+R" })}
        </div>
        </div></details>
        <details name={menuGroup} className="grid-tool-disclosure"><summary>{copy("数据", "Data")}</summary><div className="grid-tool-popover">
          {button("查找替换", "Find and replace", () => e.setFindOpen(!e.findOpen), false, { "aria-expanded": e.findOpen })}
          {button("筛选排序", "Filter and sort", () => e.setViewOpen(!e.viewOpen), false, { "aria-expanded": e.viewOpen })}
        </div></details>
        <details name={menuGroup} className="grid-tool-disclosure"><summary>{copy("视图", "View")}</summary><div className="grid-tool-popover">
          {button("冻结首行数据", "Freeze first data row", () => e.freeze.update("first-row"), !e.canChangeView)}
          {button("冻结首列", "Freeze first column", () => e.freeze.update("first-column"), !e.canChangeView)}
          {button("冻结当前单元格之前的行列", "Freeze above and left of selection", () => e.freeze.update("selection", range), !e.canChangeView || !range)}
          {button("取消冻结", "Clear freezing", () => e.freeze.update("clear"), !e.canChangeView)}
          {button("切换表格导航", "Toggle table navigation", e.toggleNavigation, false)}
          {button("切换 AI 助手", "Toggle AI assistant", e.toggleChat, false)}
          <small>{copy("表头始终固定；冻结仅保存在本机的个人视图，不改变原始 Excel 设置。", "Field headers stay fixed. Freezing is a personal view on this device; original Excel settings stay unchanged.")}</small>
        </div></details>
      <div className="grid-common-format-toolbar" aria-label={copy("常用格式", "Common formatting")}>
        <select aria-label={copy("字体", "Font")} disabled={disabled} value={format.fontFamily || "Arial"} onChange={(event) => void e.format({ fontFamily: event.target.value })}>
          {["Arial", "Calibri", "Microsoft YaHei", "SimSun", "Times New Roman"].map((font) => <option key={font}>{font}</option>)}
        </select>
        <select aria-label={copy("字号", "Font size")} disabled={disabled} value={format.fontSizePx || 14} onChange={(event) => void e.format({ fontSizePx: Number(event.target.value) })}>
          {[8, 10, 12, 14, 16, 18, 20, 24, 32, 48].map((size) => <option key={size}>{size}</option>)}
        </select>
        {button("加粗", "Bold", () => void e.format({ fontWeight: format.fontWeight === "bold" ? "normal" : "bold" }), disabled, { "aria-pressed": format.fontWeight === "bold" })}
        {button("斜体", "Italic", () => void e.format({ fontStyle: format.fontStyle === "italic" ? "normal" : "italic" }), disabled, { "aria-pressed": format.fontStyle === "italic" })}
        {button("下划线", "Underline", () => void e.format({ textDecoration: format.textDecoration?.includes("underline") ? [] : ["underline"] }), disabled, { "aria-pressed": Boolean(format.textDecoration?.includes("underline")) })}
        <label className="grid-color-label">{copy("文字色", "Text color")}<input type="color" aria-label={copy("文字色", "Text color")} disabled={disabled} value={format.textColor || "#172b4d"} onChange={(event) => void e.format({ textColor: event.target.value })} /></label>
        <label className="grid-color-label">{copy("底色", "Fill color")}<input type="color" aria-label={copy("底色", "Fill color")} disabled={disabled} value={format.backgroundColor || "#ffffff"} onChange={(event) => void e.format({ backgroundColor: event.target.value })} /></label>
        <select aria-label={copy("对齐", "Alignment")} disabled={disabled} value={format.horizontalAlign || "left"} onChange={(event) => void e.format({ horizontalAlign: event.target.value })}>
          <option value="left">{copy("左对齐", "Align left")}</option><option value="center">{copy("居中", "Center")}</option><option value="right">{copy("右对齐", "Align right")}</option>
        </select>
      </div>
      <details name={menuGroup} className="grid-tool-disclosure"><summary>{copy("格式", "Format")}</summary>
      <div className="grid-format-toolbar grid-tool-popover" aria-label={copy("单元格格式", "Cell formatting")}>
        {button("自动换行", "Wrap text", () => void e.format({ wrapText: !format.wrapText }), disabled, { "aria-pressed": Boolean(format.wrapText) })}
        <select aria-label={copy("边框", "Borders")} value="" disabled={disabled} onChange={(event) => {
          const side = { style: "solid", widthPx: 1, color: "#8191a8" };
          void e.format({ border: event.target.value === "all" ? { top: side, right: side, bottom: side, left: side } : null });
        }}><option value="" disabled>{copy("边框", "Borders")}</option><option value="all">{copy("所有边框", "All borders")}</option><option value="none">{copy("恢复列默认边框", "Reset to column borders")}</option></select>
        <select aria-label={copy("数字格式", "Number format")} disabled={disabled} value={format.numberFormat || "general"} onChange={(event) => void e.format({ numberFormat: event.target.value })}>
          <option value="general">{copy("常规", "General")}</option><option value="0">{copy("整数", "Integer")}</option><option value="0.00">{copy("两位小数", "2 decimals")}</option><option value="#,##0.00">{copy("千分位", "Thousands")}</option><option value="0.00%">{copy("百分比", "Percent")}</option>
        </select>
        {button("清除单元格格式", "Clear cell formatting", () => void e.format(null))}
        {button("自适应选中列", "Auto-fit selected columns", () => void e.autoFit("column", selectedCells.map((cell) => cell.column.id)))}
        {button("自适应选中行", "Auto-fit selected rows", () => void e.autoFit("row", selectedCells.map((cell) => cell.rowId)))}
        <small>{copy("按已加载可见数据、实际字体与换行测量；合并单元格跳过；支持撤销。", "Measure loaded visible data with rendered fonts and wrapping; skip merged cells; undo supported.")}</small>
      </div>
      </details>
      {structureActions ? <details name={menuGroup} className="grid-tool-disclosure"><summary>{copy("行列与合并", "Rows & merge")}</summary><div className="grid-tool-popover">{structureActions}</div></details> : null}
      </div>
      <div className="grid-edit-status" role="status" hidden={!e.message && !view.filters.length && !view.sorts.length}>
        {e.message || copy("选中区域后可复制、填充或设置格式；右键行号和列头管理行列。", "Select cells to copy, fill or format. Right-click row numbers or column headers to manage them.")}
        {view.filters.length || view.sorts.length ? <span>{copy(" · 当前显示已筛选/排序", " · Current view is filtered/sorted")}</span> : null}
      </div>

      {e.findOpen ? <section className="grid-tool-panel" data-testid="grid-find-panel" aria-label={copy("查找替换", "Find and replace")}>
        <div className="grid-tool-panel-heading"><strong>{copy("查找替换", "Find and replace")}</strong>{button("关闭查找", "Close find", () => { e.setFindOpen(false); panelTrigger.current?.focus(); }, false)}</div>
        <div className="grid-tool-fields">
          <label>{copy("查找", "Find")}<input ref={searchRef} aria-label={copy("查找", "Find")} value={e.query} onChange={(event) => e.setQuery(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") { event.preventDefault(); e.findNext(); } if (event.key === "Escape") e.setFindOpen(false); }} /></label>
          <label>{copy("替换为", "Replace with")}<input aria-label={copy("替换为", "Replace with")} value={e.replacement} onChange={(event) => e.setReplacement(event.target.value)} /></label>
          <label className="grid-check-label"><input type="checkbox" checked={e.caseSensitive} onChange={(event) => e.setCaseSensitive(event.target.checked)} />{copy("区分大小写", "Match case")}</label>
          <label className="grid-check-label"><input type="checkbox" checked={e.wholeCell} onChange={(event) => e.setWholeCell(event.target.checked)} />{copy("整格匹配", "Whole cell")}</label>
        </div>
        <div className="grid-tool-actions">
          <span>{e.matches.length ? `${Math.min(e.matchIndex + 1, e.matches.length)} / ${e.matches.length}` : copy("没有匹配项", "No matches")}</span>
          {button("上一个", "Previous match", () => e.findNext(-1), !e.matches.length)}
          {button("下一个", "Next match", () => e.findNext(), !e.matches.length)}
          {button("替换当前", "Replace current", () => void e.replace(false), disabled || !e.matches.length)}
          {button("替换全部", "Replace all", () => void e.replace(true), !e.canWrite || !e.matches.length)}
          <small>{copy("仅查找和替换当前可见数据。", "Search and replace visible data only.")}</small>
        </div>
      </section> : null}

      {e.viewOpen ? <section ref={viewPanelRef} className="grid-tool-panel" data-testid="grid-view-panel" aria-label={copy("筛选排序", "Filter and sort")}>
        <div className="grid-tool-panel-heading"><strong>{copy("筛选排序", "Filter and sort")}</strong>{button("关闭筛选面板", "Close view settings", () => { e.setViewOpen(false); panelTrigger.current?.focus(); }, false)}</div>
        <p>{copy("只改变当前显示顺序和范围；编辑始终保存到对应记录。", "Changes the current view; edits are saved to the corresponding records.")}</p>
        <fieldset disabled={Boolean(!columns.length || !e.canChangeView)}>
          <legend>{copy("筛选", "Filters")}</legend>
          <select aria-label={copy("条件关系", "Filter join")} value={view.filterJoin} onChange={(event) => setView((current) => ({ ...current, filterJoin: event.target.value }))}><option value="and">{copy("满足全部条件", "Match all conditions")}</option><option value="or">{copy("满足任一条件", "Match any condition")}</option></select>
          {view.filters.map((filter, index) => <div className="grid-rule-row" key={index}>
            <select aria-label={copy("筛选列", "Filter column")} value={filter.columnKey} onChange={(event) => changeRule("filters", index, { columnKey: event.target.value })}><option value="">{copy("选择列", "Choose column")}</option>{columnOptions}</select>
            <select aria-label={copy("筛选条件", "Filter operator")} value={filter.operator} onChange={(event) => changeRule("filters", index, { operator: event.target.value })}>{filterOptions.map(([value, zh, en]) => <option key={value} value={value}>{copy(zh, en)}</option>)}</select>
            <input aria-label={copy("筛选值", "Filter value")} disabled={["empty", "notEmpty"].includes(filter.operator)} value={filter.value} onChange={(event) => changeRule("filters", index, { value: event.target.value })} />
            {button("移除条件", "Remove filter", () => removeRule("filters", index), false)}
          </div>)}
          {button("添加筛选", "Add filter", () => setView((current) => ({ ...current, filters: [...current.filters, { columnKey: "", operator: "contains", value: "" }] })), false)}
        </fieldset>
        {e.hasMerges ? <p>{copy("表中有合并单元格，请取消合并后再排序。", "Unmerge cells before sorting this table.")}</p> : null}
        <fieldset disabled={Boolean(!columns.length || !e.canChangeView || e.hasMerges)}>
          <legend>{copy("排序（从上到下优先）", "Sort (top rule first)")}</legend>
          {view.sorts.map((sort, index) => <div className="grid-rule-row" key={index}>
            <select aria-label={copy("排序列", "Sort column")} value={sort.columnKey} onChange={(event) => changeRule("sorts", index, { columnKey: event.target.value })}><option value="">{copy("选择列", "Choose column")}</option>{columnOptions}</select>
            {button("升序", "Sort ascending", () => changeRule("sorts", index, { direction: "asc" }), false, { "aria-pressed": sort.direction === "asc" })}
            {button("降序", "Sort descending", () => changeRule("sorts", index, { direction: "desc" }), false, { "aria-pressed": sort.direction === "desc" })}
            {button("移除排序", "Remove sort", () => removeRule("sorts", index), false)}
          </div>)}
          {button("添加排序", "Add sort", () => setView((current) => ({ ...current, sorts: [...current.sorts, { columnKey: "", direction: "asc" }] })), false)}
        </fieldset>
        {button("清除筛选排序", "Clear filters and sorts", () => setView({ filters: [], filterJoin: "and", sorts: [] }), !e.canChangeView)}
      </section> : null}

      {e.menu ? <div className="grid-context-menu" data-testid="grid-context-menu" role="menu" style={{ left: e.menu.x, top: e.menu.y }} onKeyDown={(event) => { if (event.key === "Escape") e.setMenu(null); }}>
        <strong>{copy(`已选 ${e.menu.ids.length} ${e.menu.kind === "row" ? "行" : "列"}`, `${e.menu.ids.length} ${e.menu.kind}s selected`)}</strong>
        {e.menu.kind === "row" ? <>
          {button("上方插入行", "Insert rows above", () => e.structure("before"), !e.canWrite, { role: "menuitem" })}
          {button("下方插入行", "Insert rows below", () => e.structure("after"), !e.canWrite, { role: "menuitem" })}
          {button("复制行", "Duplicate rows", () => e.structure("duplicate"), !e.canWrite, { role: "menuitem" })}
        </> : <>
          {button("左侧插入列", "Insert columns before", () => e.structure("before"), !e.canWrite, { role: "menuitem" })}
          {button("右侧插入列", "Insert columns after", () => e.structure("after"), !e.canWrite, { role: "menuitem" })}
          {button("重命名列", "Rename column", () => e.structure("rename"), !e.canWrite || e.menu.ids.length !== 1, { role: "menuitem" })}
        </>}
        {button("自适应选中行列", "Auto-fit selection", () => void e.autoFit(e.menu.kind, e.menu.ids), !e.canWrite, { role: "menuitem" })}
        {button(e.menu.kind === "row" ? "上移" : "左移", "Move previous", () => e.structure("previous"), !e.canWrite || Boolean(view.sorts.some((s) => s.columnKey)), { role: "menuitem" })}
        {button(e.menu.kind === "row" ? "下移" : "右移", "Move next", () => e.structure("next"), !e.canWrite || Boolean(view.sorts.some((s) => s.columnKey)), { role: "menuitem" })}
        {button(e.menu.kind === "row" ? "删除行" : "删除列", e.menu.kind === "row" ? "Delete rows" : "Delete columns", () => e.structure("delete"), !e.canWrite, { role: "menuitem", className: "grid-danger" })}
        {button("关闭菜单", "Close menu", () => e.setMenu(null), false, { role: "menuitem" })}
      </div> : null}

      {e.dialog ? <div className="grid-dialog-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !e.working) e.setDialog(null); }}>
        <section className="grid-edit-dialog" role="dialog" aria-modal="true" aria-labelledby="grid-dialog-title" ref={dialogRef} onKeyDown={(event) => {
          if (event.key === "Escape" && !e.working) e.setDialog(null);
          if (event.key === "Tab") {
            const nodes = [...event.currentTarget.querySelectorAll("input, button:not(:disabled)")];
            const next = (nodes.indexOf(document.activeElement) + (event.shiftKey ? -1 : 1) + nodes.length) % nodes.length;
            event.preventDefault(); nodes[next]?.focus();
          }
        }}>
          <h3 id="grid-dialog-title">{e.dialog.action === "rename" ? copy("重命名列", "Rename column") : copy("删除选中行列", "Delete selected rows or columns")}</h3>
          {e.dialog.action === "rename" ? <input aria-label={copy("列名称", "Column name")} maxLength={200} value={e.dialog.title} onChange={(event) => e.setDialog({ ...e.dialog, title: event.target.value })} onKeyDown={(event) => { if (event.key === "Enter") void e.confirmDialog(); }} /> : <p>{copy(`将删除 ${e.dialog.ids.length} ${e.dialog.kind === "row" ? "行" : "列"}及其中的内容。保存后可撤销。`, `Delete ${e.dialog.ids.length} ${e.dialog.kind}s and their contents. You can undo after saving.`)}</p>}
          <div className="grid-tool-actions">{button("取消", "Cancel", () => e.setDialog(null), e.working)}{button(e.dialog.action === "rename" ? "保存" : "确认删除", e.dialog.action === "rename" ? "Save" : "Confirm delete", () => void e.confirmDialog(), !e.canWrite)}</div>
        </section>
      </div> : null}
    </div>
  );
}
