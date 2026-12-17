import WorkbenchIcon from "./WorkbenchIcon.jsx";
import { useEffect, useRef, useState } from "react";
import { listTablesV2 } from "./api.js";
import { isEnvelopeSuccess, readEnvelope } from "./appRuntime.js";
import "./tableNavigation.css";

export function useNavigationHistory(identity, workspaceId, tableId, name, ready) {
  const persistentKey = identity && workspaceId ? `aitable.navigation.v1:${encodeURIComponent(identity)}:${encodeURIComponent(workspaceId)}` : "";
  const key = persistentKey || `session:${workspaceId}`;
  const lastVisit = useRef("");
  const [record, setRecord] = useState({ key: "", favorites: [], recent: [], tabs: [] });
  useEffect(() => {
    lastVisit.current = "";
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(persistentKey) || "{}"); } catch { /* Local storage is optional. */ }
    const valid = (items) => Array.isArray(items) ? items.filter((item) => typeof item?.tableId === "string" && typeof item?.name === "string").slice(0, 50) : [];
    setRecord({ key, favorites: persistentKey ? valid(saved?.favorites) : [], recent: persistentKey ? valid(saved?.recent) : [], tabs: [] });
  }, [key]);
  useEffect(() => {
    if (!ready || !tableId || lastVisit.current === `${key}:${tableId}`) return;
    lastVisit.current = `${key}:${tableId}`;
    setRecord((previous) => {
      if (previous.key !== key) return previous;
      const item = { tableId, name: name || tableId, visitedAt: Date.now() };
      return { ...previous, recent: [item, ...previous.recent.filter((entry) => entry.tableId !== tableId)].slice(0, 8), tabs: [...previous.tabs.filter((entry) => entry.tableId !== tableId), item].slice(-5) };
    });
  }, [key, tableId, name, ready]);
  useEffect(() => {
    if (!persistentKey || record.key !== key) return;
    try { localStorage.setItem(persistentKey, JSON.stringify({ favorites: record.favorites, recent: record.recent })); } catch { /* Keep the in-memory navigation usable. */ }
  }, [key, persistentKey, record]);
  return {
    ...(record.key === key ? record : { favorites: [], recent: [], tabs: [] }),
    toggleFavorite(item) { setRecord((previous) => ({ ...previous, favorites: previous.favorites.some((entry) => entry.tableId === item.tableId) ? previous.favorites.filter((entry) => entry.tableId !== item.tableId) : [...previous.favorites, { tableId: item.tableId, name: item.name || item.tableId }].slice(-50) })); },
    closeTab(id) { setRecord((previous) => ({ ...previous, tabs: previous.tabs.filter((item) => item.tableId !== id) })); },
  };
}

export default function TableNavigation({ workspaceId, workspaceName, tableId, history, busy, onSelect, onCreate, onClose, lang, refreshKey, children }) {
  const copy = (zh, en) => lang === "zh" ? zh : en;
  const [query, setQuery] = useState("");
  const [items, setItems] = useState([]);
  const [nextOffset, setNextOffset] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const request = useRef(0);
  const searchRef = useRef(null);
  async function load(offset = 0) {
    const id = ++request.current;
    setLoading(true); setError("");
    try {
      const response = readEnvelope(await listTablesV2(query.trim(), 30, { workspaceId, offset }));
      if (id !== request.current) return;
      if (!isEnvelopeSuccess(response)) throw new Error(response.message || copy("加载失败", "Could not load tables"));
      const page = response.data?.tables || [];
      setItems((previous) => offset ? [...new Map([...previous, ...page].map((item) => [item.tableId, item])).values()] : page);
      setNextOffset(response.data?.hasMore ? response.data.nextOffset : null);
    } catch (failure) {
      if (id === request.current) setError(failure.message);
    } finally { if (id === request.current) setLoading(false); }
  }
  useEffect(() => {
    ++request.current; setItems([]); setNextOffset(null); setLoading(true);
    const timer = setTimeout(() => void load(), 200);
    return () => { clearTimeout(timer); ++request.current; };
  }, [workspaceId, query, refreshKey, revision]);
  useEffect(() => { searchRef.current?.focus(); }, []);
  const row = (item, section) => (
    <div className={`table-nav-row ${item.tableId === tableId ? "is-current" : ""}`} key={`${section}:${item.tableId}`}>
      <button type="button" className="table-nav-select" disabled={busy} aria-current={item.tableId === tableId ? "page" : undefined} title={`${item.name || item.tableId} · ${item.tableId}`} onClick={() => onSelect(item)}>
        <span className="table-nav-icon"><WorkbenchIcon name="table" /></span>
        <span><strong>{item.name || item.tableId}</strong></span>
      </button>
      <button type="button" className="table-nav-star" aria-label={`${copy("收藏", "Favorite")} ${item.name || item.tableId}`} aria-pressed={history.favorites.some((entry) => entry.tableId === item.tableId)} onClick={() => history.toggleFavorite(item)}><WorkbenchIcon name="star" filled={history.favorites.some((entry) => entry.tableId === item.tableId)} /></button>
    </div>
  );
  return <aside className="table-navigation" aria-label={copy("表格导航", "Table navigation")} onKeyDown={(event) => {
    if (event.key === "Escape") onClose();
    if (event.key === "Tab" && window.matchMedia("(max-width: 1080px)").matches) {
      const controls = [...event.currentTarget.querySelectorAll("button:not(:disabled), input")];
      const first = controls[0], last = controls.at(-1);
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    }
  }}>
    <div className="table-nav-heading"><div><span>{copy("工作区", "WORKSPACE")}</span><strong>{workspaceName}</strong></div><button type="button" className="ghost-button" onClick={onClose} aria-label={copy("收起表格导航", "Close table navigation")}><WorkbenchIcon name="left" /></button></div>
    <label className="table-nav-search"><WorkbenchIcon name="search" /><input ref={searchRef} aria-label={copy("搜索表格", "Search tables")} placeholder={copy("搜索名称或表格 ID…", "Search name or table ID…")} value={query} onChange={(event) => setQuery(event.target.value)} /></label>
    <button type="button" className="table-nav-create" disabled={busy || !onCreate} onClick={onCreate}><WorkbenchIcon name="plus" /> {copy("新建表格", "New table")}</button>
    <div className="table-nav-scroll">
      {!query.trim() && children}
      {!query.trim() && <><section><h3><WorkbenchIcon name="star" /> {copy("收藏", "Favorites")}</h3>{history.favorites.length ? history.favorites.map((item) => row(item, "favorite")) : <p className="table-nav-empty">{copy("点击表格旁的星标，方便下次找到", "Star a table to find it here")}</p>}</section>
      <section><h3><WorkbenchIcon name="recent" /> {copy("最近访问", "Recently opened")}</h3>{history.recent.length ? history.recent.map((item) => row(item, "recent")) : <p className="table-nav-empty">{copy("打开过的表格会显示在这里", "Tables you open appear here")}</p>}</section></>}
      <section><h3><WorkbenchIcon name="table" /> {query.trim() ? copy("搜索结果", "Search results") : copy("全部表格", "All tables")} <span>{items.length}</span></h3>
        {items.map((item) => row(item, "all"))}
        {!loading && !error && !items.length && <p className="table-nav-empty">{query.trim() ? copy("没有匹配的表格，试试其他关键词", "No matches. Try another search.") : copy("这个工作区还没有表格", "No tables in this workspace yet")}</p>}
        {loading && <p role="status" className="table-nav-empty">{copy("正在加载…", "Loading…")}</p>}
        {error && <div role="alert" className="table-nav-error">{error}<button type="button" onClick={() => setRevision((value) => value + 1)}>{copy("重试", "Retry")}</button></div>}
        {nextOffset !== null && <button className="table-nav-more" type="button" disabled={loading} onClick={() => load(nextOffset)}>{copy("加载更多表格", "Load more tables")}</button>}
      </section>
    </div>
    <footer>{copy("收藏与最近访问仅保存在本机，按用户和工作区独立记录。", "Favorites and recent visits stay on this device, separately for each user and workspace.")}</footer>
  </aside>;
}
