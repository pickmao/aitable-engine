export const DEMO_TABLE_ID = "v2_react_fabric_demo";

export function buildDemoTable() {
  return {
    meta: {
      version: "tablespec.v2",
      name: "Quarterly Operating Ledger",
      description: "Spreadsheet workspace demo with DOM grid and selection overlay.",
      locale: "en-US",
    },
    columns: [
      { id: "col_001", key: "item", title: "Item", type: "text" },
      { id: "col_002", key: "income", title: "Income", type: "number" },
      { id: "col_003", key: "expense", title: "Expense", type: "number" },
      { id: "col_004", key: "balance", title: "Balance", type: "number" },
    ],
    columnOrder: ["col_001", "col_002", "col_003", "col_004"],
    rows: [
      {
        id: "row_001",
        cells: { item: "Salary", income: 10000, expense: 0, balance: 10000 },
      },
      {
        id: "row_002",
        cells: { item: "Rent", income: 0, expense: 3000, balance: -3000 },
      },
      {
        id: "row_003",
        cells: { item: "Meals", income: 0, expense: 1500, balance: -1500 },
      },
    ],
    summaries: [],
    version: 1,
  };
}
