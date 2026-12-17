"""Self-contained read-only AITable grid for MCP Apps hosts."""

TABLE_WIDGET_HTML = r"""
<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <style>
      :root {
        color-scheme: light dark;
        --bg: #ffffff;
        --surface: #f7f8fa;
        --surface-strong: #eef1f5;
        --text: #172033;
        --muted: #687386;
        --border: #dce1e8;
        --accent: #5b5bd6;
        --accent-soft: #eeeeff;
        --danger: #b42318;
        --shadow: 0 10px 30px rgba(21, 27, 38, 0.08);
      }

      @media (prefers-color-scheme: dark) {
        :root {
          --bg: #17191d;
          --surface: #202329;
          --surface-strong: #292d35;
          --text: #f4f5f7;
          --muted: #aeb6c4;
          --border: #363b45;
          --accent: #9b9bf8;
          --accent-soft: #29294a;
          --danger: #ff8a80;
          --shadow: none;
        }
      }

      * { box-sizing: border-box; }

      body {
        margin: 0;
        padding: 12px;
        background: transparent;
        color: var(--text);
        font: 13px/1.45 ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      }

      .app {
        overflow: hidden;
        border: 1px solid var(--border);
        border-radius: 14px;
        background: var(--bg);
        box-shadow: var(--shadow);
      }

      .toolbar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        padding: 12px 14px;
        border-bottom: 1px solid var(--border);
      }

      .identity { min-width: 0; }
      .eyebrow {
        display: flex;
        align-items: center;
        gap: 7px;
        margin-bottom: 3px;
        color: var(--muted);
        font-size: 11px;
        font-weight: 650;
        letter-spacing: 0.04em;
        text-transform: uppercase;
      }

      .mark {
        width: 8px;
        height: 8px;
        border-radius: 3px;
        background: linear-gradient(135deg, #7b61ff, #47c2ff);
        box-shadow: 0 0 0 3px var(--accent-soft);
      }

      h1 {
        overflow: hidden;
        margin: 0;
        font-size: 16px;
        line-height: 1.25;
        text-overflow: ellipsis;
        white-space: nowrap;
      }

      button {
        flex: 0 0 auto;
        border: 1px solid var(--border);
        border-radius: 9px;
        padding: 7px 11px;
        background: var(--surface);
        color: var(--text);
        font: inherit;
        font-weight: 600;
        cursor: pointer;
      }

      button:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
      button:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
      button:disabled { cursor: wait; opacity: 0.55; }

      .meta {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        padding: 8px 14px;
        border-bottom: 1px solid var(--border);
        background: var(--surface);
        color: var(--muted);
      }

      .chip {
        border: 1px solid var(--border);
        border-radius: 999px;
        padding: 2px 7px;
        background: var(--bg);
        white-space: nowrap;
      }

      .grid-wrap {
        max-height: min(520px, 65vh);
        overflow: auto;
      }

      table {
        width: max-content;
        min-width: 100%;
        border-collapse: separate;
        border-spacing: 0;
        font-variant-numeric: tabular-nums;
      }

      th, td {
        min-width: 120px;
        max-width: 320px;
        height: 36px;
        padding: 7px 10px;
        overflow: hidden;
        border-right: 1px solid var(--border);
        border-bottom: 1px solid var(--border);
        text-align: left;
        text-overflow: ellipsis;
        white-space: nowrap;
      }

      thead th {
        position: sticky;
        top: 0;
        z-index: 2;
        background: var(--surface-strong);
        font-weight: 650;
      }

      th.row-number {
        position: sticky;
        left: 0;
        z-index: 1;
        min-width: 48px;
        width: 48px;
        background: var(--surface);
        color: var(--muted);
        text-align: center;
      }

      thead th.row-number { z-index: 3; background: var(--surface-strong); }
      tbody tr:hover td { background: var(--accent-soft); }
      tbody tr:hover th.row-number { color: var(--accent); }
      tr:last-child td, tr:last-child th { border-bottom: 0; }
      th:last-child, td:last-child { border-right: 0; }

      .state {
        padding: 34px 18px;
        color: var(--muted);
        text-align: center;
      }

      .state.error { color: var(--danger); }
      .state strong { display: block; margin-bottom: 4px; color: inherit; }

      .footer {
        display: flex;
        justify-content: space-between;
        gap: 12px;
        padding: 8px 14px;
        border-top: 1px solid var(--border);
        color: var(--muted);
        font-size: 11px;
      }

      @media (max-width: 520px) {
        body { padding: 6px; }
        .app { border-radius: 10px; }
        th, td { min-width: 104px; }
        .footer { flex-direction: column; gap: 2px; }
      }
    </style>
  </head>
  <body>
    <main class="app" aria-label="AITable &#21482;&#35835;&#34920;&#26684;">
      <header class="toolbar">
        <div class="identity">
          <div class="eyebrow"><span class="mark"></span>AITable &middot; MCP Apps</div>
          <h1 id="title">&#27491;&#22312;&#31561;&#24453;&#34920;&#26684;&#25968;&#25454;&hellip;</h1>
        </div>
        <button id="refresh" type="button" disabled>&#21047;&#26032;</button>
      </header>
      <section id="meta" class="meta" aria-label="&#34920;&#26684;&#20449;&#24687;"></section>
      <section id="content" class="state" aria-live="polite">&#27491;&#22312;&#36830;&#25509; MCP &#24037;&#20855;&#32467;&#26524;&hellip;</section>
      <footer class="footer">
        <span id="status">&#21482;&#35835;&#39044;&#35272;</span>
        <span>&#25968;&#25454;&#30001; AITable MCP &#26381;&#21153;&#25552;&#20379;</span>
      </footer>
    </main>

    <script>
      (() => {
        const title = document.getElementById("title");
        const meta = document.getElementById("meta");
        const content = document.getElementById("content");
        const refresh = document.getElementById("refresh");
        const status = document.getElementById("status");
        const pendingRequests = new Map();
        let nextRequestId = 1;
        let latestToolInput = null;
        let latestData = null;

        function text(value, fallback = "") {
          if (value === null || value === undefined) return fallback;
          if (typeof value === "object") {
            try { return JSON.stringify(value); } catch { return String(value); }
          }
          return String(value);
        }

        function replaceChildren(node, children) {
          node.replaceChildren(...children);
        }

        function makeChip(label) {
          const chip = document.createElement("span");
          chip.className = "chip";
          chip.textContent = label;
          return chip;
        }

        function renderError(message) {
          latestData = null;
          title.textContent = "\u8868\u683c\u52a0\u8f7d\u5931\u8d25";
          replaceChildren(meta, []);
          content.className = "state error";
          const strong = document.createElement("strong");
          strong.textContent = "\u65e0\u6cd5\u663e\u793a\u8868\u683c";
          const detail = document.createElement("span");
          detail.textContent = text(message, "\u672a\u77e5\u9519\u8bef");
          replaceChildren(content, [strong, detail]);
          refresh.disabled = !latestToolInput;
          status.textContent = "\u8bfb\u53d6\u5931\u8d25";
        }

        function render(payload) {
          const envelope = payload && typeof payload === "object" ? payload : {};
          if (envelope.ok === false) {
            renderError(envelope.error?.message || "MCP \u5de5\u5177\u8fd4\u56de\u5931\u8d25");
            return;
          }
          const data = envelope.data && typeof envelope.data === "object"
            ? envelope.data
            : envelope;
          const columns = Array.isArray(data.columns) ? data.columns : [];
          const rows = Array.isArray(data.rows) ? data.rows : [];
          if (!columns.length && !rows.length && !data.tableId) {
            renderError("\u5de5\u5177\u7ed3\u679c\u4e2d\u6ca1\u6709\u53ef\u663e\u793a\u7684\u8868\u683c\u6570\u636e");
            return;
          }

          latestData = data;
          title.textContent = text(data.name, text(data.tableId, "AITable \u8868\u683c"));
          const chips = [
            makeChip(`\u8303\u56f4 ${text(data.range, "-")}`),
            makeChip(`\u7248\u672c ${text(data.version, "-")}`),
            makeChip(`\u663e\u793a ${rows.length} \u884c \u00d7 ${columns.length} \u5217`),
          ];
          if (Number.isFinite(data.rowCount) && Number.isFinite(data.columnCount)) {
            chips.push(makeChip(`\u603b\u8ba1 ${data.rowCount} \u884c \u00d7 ${data.columnCount} \u5217`));
          }
          replaceChildren(meta, chips);

          const table = document.createElement("table");
          const thead = document.createElement("thead");
          const headerRow = document.createElement("tr");
          const corner = document.createElement("th");
          corner.className = "row-number";
          corner.scope = "col";
          corner.textContent = "#";
          headerRow.appendChild(corner);
          for (const column of columns) {
            const th = document.createElement("th");
            th.scope = "col";
            th.textContent = text(column.title, text(column.columnKey, "\u672a\u547d\u540d\u5217"));
            th.title = `${text(column.columnKey)}${column.readonly ? " \u00b7 \u53ea\u8bfb" : ""}`;
            headerRow.appendChild(th);
          }
          thead.appendChild(headerRow);
          table.appendChild(thead);

          const tbody = document.createElement("tbody");
          for (const row of rows) {
            const tr = document.createElement("tr");
            const rowNumber = document.createElement("th");
            rowNumber.className = "row-number";
            rowNumber.scope = "row";
            rowNumber.textContent = text(Number(row.index) + 1, "-");
            rowNumber.title = text(row.rowId);
            tr.appendChild(rowNumber);

            const cells = Array.isArray(row.cells) ? row.cells : [];
            const cellByKey = new Map(cells.map((cell) => [cell.columnKey, cell]));
            for (const column of columns) {
              const td = document.createElement("td");
              const cell = cellByKey.get(column.columnKey) || {};
              const display = text(cell.display);
              td.textContent = display;
              td.title = display;
              tr.appendChild(td);
            }
            tbody.appendChild(tr);
          }
          table.appendChild(tbody);

          const wrap = document.createElement("div");
          wrap.className = "grid-wrap";
          wrap.appendChild(table);
          content.className = "";
          replaceChildren(content, [wrap]);
          refresh.disabled = false;
          status.textContent = `\u53ea\u8bfb\u9884\u89c8 \u00b7 ${text(data.tableId)}`;
        }

        function notify(method, params) {
          window.parent.postMessage({ jsonrpc: "2.0", method, params }, "*");
        }

        function request(method, params) {
          const id = nextRequestId++;
          window.parent.postMessage({ jsonrpc: "2.0", id, method, params }, "*");
          return new Promise((resolve, reject) => {
            pendingRequests.set(id, { resolve, reject });
          });
        }

        window.addEventListener("message", (event) => {
          if (event.source !== window.parent) return;
          const message = event.data;
          if (!message || message.jsonrpc !== "2.0") return;

          if (message.id !== undefined && pendingRequests.has(message.id)) {
            const pending = pendingRequests.get(message.id);
            pendingRequests.delete(message.id);
            if (message.error) pending.reject(message.error);
            else pending.resolve(message.result);
            return;
          }

          if (message.method === "ui/notifications/tool-input") {
            latestToolInput = message.params || null;
          }
          if (message.method === "ui/notifications/tool-result") {
            render(message.params?.structuredContent);
          }
        }, { passive: true });

        async function initializeBridge() {
          await request("ui/initialize", {
            appInfo: { name: "aitable-table-view", version: "0.1.0" },
            appCapabilities: {},
            protocolVersion: "2026-01-26",
          });
          notify("ui/notifications/initialized", {});
        }

        const bridgeReady = initializeBridge();

        refresh.addEventListener("click", async () => {
          await bridgeReady;
          const windowInfo = latestData?.window || {};
          const argumentsFromResult = latestData ? {
            table_id: latestData.tableId,
            start_row: windowInfo.startRow ?? 0,
            end_row: windowInfo.endRow ?? 19,
            start_col: windowInfo.startCol ?? 0,
            end_col: windowInfo.endCol ?? 7,
          } : {};
          const args = latestToolInput || argumentsFromResult;
          if (!args.table_id) return;
          refresh.disabled = true;
          refresh.textContent = "\u5237\u65b0\u4e2d\u2026";
          status.textContent = "\u6b63\u5728\u8bfb\u53d6\u6700\u65b0\u7248\u672c";
          try {
            const result = await request("tools/call", {
              name: "render_table",
              arguments: args,
            });
            render(result?.structuredContent);
          } catch (error) {
            renderError(error?.message || "\u5237\u65b0\u5931\u8d25");
          } finally {
            refresh.textContent = "\u5237\u65b0";
            refresh.disabled = false;
          }
        });

        if (window.openai?.toolInput) latestToolInput = window.openai.toolInput;
        if (window.openai?.toolOutput) render(window.openai.toolOutput);
      })();
    </script>
  </body>
</html>
""".strip()
