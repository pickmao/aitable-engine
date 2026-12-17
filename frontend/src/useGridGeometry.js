import { useEffect, useState } from "react";
export default function useGridGeometry(viewport, rows, columns, version) {
  const [geometry, setGeometry] = useState({});
  useEffect(() => {
    const area = viewport.current;
    if (!area) return undefined;
    let frame;
    const measure = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const header = area.querySelector("thead"), corner = area.querySelector(".row-header-corner");
        const next = { headerHeight: header?.getBoundingClientRect().height || 41, rowHeaderWidth: corner?.getBoundingClientRect().width || 58,
          rowSizes: rows.map((row) => area.querySelector(`[data-grid-row-header="${CSS.escape(row.id)}"]`)?.getBoundingClientRect().height || 41),
          columnSizes: columns.map((column) => area.querySelector(`[data-grid-column-header="${CSS.escape(column.id)}"]`)?.getBoundingClientRect().width || 132) };
        setGeometry((old) => JSON.stringify(old) === JSON.stringify(next) ? old : next);
      });
    };
    const observer = new ResizeObserver(measure);
    const grid = area.querySelector("table"); if (grid) observer.observe(grid);
    observer.observe(area); measure();
    return () => { cancelAnimationFrame(frame); observer.disconnect(); };
  }, [viewport, rows, columns, version]);
  return geometry;
}
