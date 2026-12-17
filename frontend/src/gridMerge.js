function uniqueInOrder(values) {
  return [...new Set(values.filter(Boolean))];
}

function isContiguous(ids, positions) {
  if (!ids.length || ids.some((id) => !positions.has(id))) {
    return false;
  }
  const indexes = ids.map((id) => positions.get(id)).sort((left, right) => left - right);
  return indexes[indexes.length - 1] - indexes[0] + 1 === indexes.length;
}

function mergeCellRefs(merge) {
  const refs = new Set();
  for (const rowId of Array.isArray(merge?.rowIds) ? merge.rowIds : []) {
    for (const columnId of Array.isArray(merge?.columnIds) ? merge.columnIds : []) {
      refs.add(`${rowId}:${columnId}`);
    }
  }
  return refs;
}

export function getSelectionMergeAction(table, selectedCells) {
  const cells = Array.isArray(selectedCells) ? selectedCells : [];
  if (!table || !cells.length) {
    return {
      action: "merge",
      enabled: false,
      reasonCode: "no_selection",
      reason: "Select a rectangular cell range first.",
    };
  }

  const selectedRefs = new Set(
    cells
      .map((cell) => cell?.column?.id && cell?.rowId
        ? `${cell.rowId}:${cell.column.id}`
        : null)
      .filter(Boolean),
  );
  const nativeMerges = Array.isArray(table.merges) ? table.merges : [];
  const touchedMerges = nativeMerges.filter((merge) => {
    const refs = mergeCellRefs(merge);
    return [...selectedRefs].some((ref) => refs.has(ref));
  });

  if (touchedMerges.length === 1) {
    const merge = touchedMerges[0];
    const refs = mergeCellRefs(merge);
    const selectionIsInsideMerge = [...selectedRefs].every((ref) => refs.has(ref));
    if (selectionIsInsideMerge && merge.id) {
      return {
        action: "unmerge",
        enabled: true,
        mergeId: merge.id,
        reason: "",
      };
    }
  }

  if (touchedMerges.length) {
    return {
      action: "merge",
      enabled: false,
      reasonCode: "overlap",
      reason: "The selection overlaps an existing merged region.",
    };
  }

  if (selectedRefs.size < 2) {
    return {
      action: "merge",
      enabled: false,
      reasonCode: "too_small",
      reason: "Select at least two cells to merge.",
    };
  }

  const rowIds = uniqueInOrder(cells.map((cell) => cell?.rowId));
  const columnIds = uniqueInOrder(cells.map((cell) => cell?.column?.id));
  const columnKeys = uniqueInOrder(cells.map((cell) => cell?.columnKey));
  if (selectedRefs.size !== rowIds.length * columnIds.length) {
    return {
      action: "merge",
      enabled: false,
      reasonCode: "not_rectangle",
      reason: "The selection must be one complete rectangle.",
    };
  }

  const rowPositions = new Map(
    (Array.isArray(table.rows) ? table.rows : []).map((row, index) => [row.id, index]),
  );
  const columnPositions = new Map(
    (Array.isArray(table.columnOrder) && table.columnOrder.length
      ? table.columnOrder
      : (Array.isArray(table.columns) ? table.columns.map((column) => column.id) : [])
    ).map((columnId, index) => [columnId, index]),
  );
  if (!isContiguous(rowIds, rowPositions) || !isContiguous(columnIds, columnPositions)) {
    return {
      action: "merge",
      enabled: false,
      reasonCode: "not_contiguous",
      reason: "Hidden rows or columns make this selection non-contiguous.",
    };
  }

  return {
    action: "merge",
    enabled: true,
    rowIds,
    columnKeys,
    reason: "",
  };
}

export function buildMergeOperation(selectionAction) {
  if (selectionAction?.action === "unmerge" && selectionAction.mergeId) {
    return { op: "unmerge_cells", merge_id: selectionAction.mergeId };
  }
  if (selectionAction?.action === "merge") {
    return {
      op: "merge_cells",
      row_ids: [...(selectionAction.rowIds || [])],
      column_keys: [...(selectionAction.columnKeys || [])],
    };
  }
  throw new Error("Selection does not have a merge action.");
}

export function buildInsertRowOperation(rowId, position) {
  if (!rowId || !["before", "after"].includes(position)) {
    throw new Error("A target row and before/after position are required.");
  }
  return {
    op: "add_row",
    cells: {},
    [position]: { by: "id", value: rowId },
  };
}
