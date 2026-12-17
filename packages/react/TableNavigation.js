import React, { useEffect, useRef, useState } from 'react';
import { WorkbenchIcon } from './workbench/index.js';

const h = React.createElement;
const pageSize = 100;
const initial = (client) => ({ client, items: [], total: 0, offset: 0, hasMore: false, loading: true, error: null, search: '', favorites: [], recent: [], opened: [] });
const unique = (values) => [...new Set(values)];

/** Authorized table catalog. Names and personal navigation state stay in this instance. */
export default function TableNavigation({ client, tableId, locale, onSelect, refreshKey, onCreate, workspaceName, onClose, showTabs = true, hidden = false, compact = false }) {
  const zh = String(locale || 'zh-CN').startsWith('zh');
  const copy = (cn, en) => zh ? cn : en;
  const [state, setState] = useState(() => initial(client));
  const [retry, setRetry] = useState(0);
  const scope = useRef(null);
  const panel = useRef(null);
  const visible = state.client === client ? state : initial(client);
  const collapsible = Boolean(onClose);
  const compactMode = compact || Boolean(globalThis.window?.matchMedia?.('(max-width: 1080px)').matches);

  useEffect(() => {
    if (hidden || !compactMode || !collapsible) return;
    const previous = document.activeElement;
    const restore = previous && !panel.current?.contains(previous) ? previous : null;
    panel.current?.querySelector('input')?.focus();
    return () => { if (restore?.isConnected) restore.focus?.(); };
  }, [hidden, compactMode, collapsible]);

  const readPage = async (current, offset) => {
    try {
      const result = await client.listTables({ limit: pageSize, offset }, { signal: current.controller.signal });
      if (scope.current !== current || current.controller.signal.aborted) return;
      if (!Array.isArray(result?.items) || result.items.some((item) => typeof item?.tableId !== 'string' || !item.tableId)) throw new Error(copy('表目录格式无效。', 'The table catalog is invalid.'));
      const total = Number.isSafeInteger(result.total) && result.total >= 0 ? result.total : null;
      setState((previous) => {
        if (previous.client !== client) return previous;
        const records = new Map((offset ? previous.items : []).map((item) => [item.tableId, item]));
        for (const item of result.items) records.set(item.tableId, item);
        const nextOffset = offset + result.items.length;
        return { ...previous, items: [...records.values()], total: total ?? records.size, offset: nextOffset,
          hasMore: result.items.length > 0 && (total === null ? result.items.length === pageSize : nextOffset < total), loading: false, error: null };
      });
    } catch (error) {
      if (scope.current !== current || current.controller.signal.aborted) return;
      const denied = [401, 403].includes(error?.status) || ['UNAUTHENTICATED', 'FORBIDDEN'].includes(String(error?.code).toUpperCase());
      setState((previous) => previous.client === client ? { ...previous, ...(denied ? { items: [], favorites: [], recent: [], opened: [], hasMore: false } : {}), loading: false, error } : previous);
    }
  };

  useEffect(() => {
    const current = { controller: new AbortController(), loading: false };
    scope.current = current;
    setState((previous) => ({ ...initial(client), favorites: previous.client === client ? previous.favorites : [], recent: previous.client === client ? previous.recent : [], opened: previous.client === client ? previous.opened : [] }));
    void readPage(current, 0);
    return () => { current.controller.abort(); if (scope.current === current) scope.current = null; };
  }, [client, refreshKey, retry]);

  useEffect(() => {
    if (!tableId || state.client !== client || !state.items.some((item) => item.tableId === tableId)) return;
    setState((previous) => ({ ...previous, recent: unique([tableId, ...previous.recent]).slice(0, 10), opened: unique([...previous.opened, tableId]) }));
  }, [client, tableId, state.items]);

  const select = (id) => {
    const item = visible.items.find((entry) => entry.tableId === id);
    if (!item) return;
    setState((previous) => previous.client === client ? { ...previous, recent: unique([id, ...previous.recent]).slice(0, 10), opened: unique([...previous.opened, id]) } : previous);
    onSelect?.(id, item);
  };
  const favorite = (id) => setState((previous) => previous.client === client ? { ...previous, favorites: previous.favorites.includes(id) ? previous.favorites.filter((value) => value !== id) : [...previous.favorites, id] } : previous);
  const tabKeyDown = (event) => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    const tabs = [...event.currentTarget.parentElement.querySelectorAll('[role=tab]')];
    const index = tabs.indexOf(event.currentTarget);
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (index + (event.key === 'ArrowLeft' ? -1 : 1) + tabs.length) % tabs.length;
    event.preventDefault();
    tabs[next].click();
    tabs[next].focus();
  };
  const loadMore = () => {
    const current = scope.current;
    if (!current || current.loading || visible.loading || !visible.hasMore) return;
    current.loading = true;
    setState((previous) => ({ ...previous, loading: true, error: null }));
    void readPage(current, visible.offset).finally(() => { current.loading = false; });
  };
  const catalog = new Map(visible.items.map((item) => [item.tableId, item]));
  const search = visible.search.trim().toLocaleLowerCase();
  const matches = (item) => !search || `${item.name || ''} ${item.description || ''}`.toLocaleLowerCase().includes(search);
  const byIds = (ids) => ids.map((id) => catalog.get(id)).filter((item) => item && matches(item));
  const navigationKeyDown = (event) => {
    if (hidden) return;
    if (event.key === 'Escape' && onClose) {
      event.stopPropagation();
      onClose();
    }
    if (event.key !== 'Tab' || !onClose || !(compact || globalThis.window?.matchMedia?.('(max-width: 1080px)').matches)) return;
    const controls = [...event.currentTarget.querySelectorAll('button:not(:disabled):not([tabindex="-1"]), input:not(:disabled)')];
    const first = controls[0];
    const last = controls.at(-1);
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
    if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
  };
  const emptyText = (sectionId) => sectionId === 'favorites'
    ? copy('点击表格旁的星标，方便下次找到', 'Star a table to find it here')
    : sectionId === 'recent'
      ? copy('打开过的表格会显示在这里', 'Tables you open appear here')
      : search ? copy('没有匹配的表格，试试其他关键词', 'No matches. Try another search.') : copy('这个工作区还没有表格', 'No tables in this workspace yet');
  const section = (title, items, sectionId, icon) => h('section', { className: 'aitable-table-section', 'aria-label': title, 'data-navigation-section': sectionId },
    h('h3', null, h(WorkbenchIcon, { name: icon }), h('span', { className: 'aitable-nav-section-title' }, title), sectionId === 'all' && h('span', { className: 'aitable-nav-count' }, items.length)),
    items.length ? h('ul', null, ...items.map((item) => h('li', { key: item.tableId, className: `aitable-table-item${item.tableId === tableId ? ' is-current' : ''}` },
      h('button', { type: 'button', className: 'aitable-nav-select', onClick: () => select(item.tableId), 'aria-current': item.tableId === tableId ? 'page' : undefined, title: item.description || item.name || item.tableId, 'data-table-target': item.tableId },
        h('span', { className: 'aitable-nav-table-icon' }, h(WorkbenchIcon, { name: 'table' })), h('span', { className: 'aitable-nav-table-name' }, h('strong', null, item.name || item.tableId))),
      h('button', { type: 'button', className: 'aitable-favorite-toggle', onClick: () => favorite(item.tableId), 'aria-label': `${copy('收藏', 'Favorite')} ${item.name || item.tableId}`, 'aria-pressed': visible.favorites.includes(item.tableId) }, h(WorkbenchIcon, { name: 'star', filled: visible.favorites.includes(item.tableId) })))))
      : !visible.loading && h('p', { className: 'aitable-nav-empty' }, emptyText(sectionId)),
    sectionId === 'all' && visible.loading && h('p', { role: 'status', className: 'aitable-nav-empty' }, copy('加载中…', 'Loading…')),
    sectionId === 'all' && visible.error && h('div', { role: 'alert', className: 'aitable-error aitable-nav-error' }, visible.error.message || String(visible.error), h('button', { type: 'button', onClick: () => setRetry((value) => value + 1) }, copy('重试', 'Retry'))),
    sectionId === 'all' && visible.hasMore && h('button', { type: 'button', className: 'aitable-nav-more', onClick: loadMore, disabled: visible.loading }, copy('加载更多', 'Load more')));
  return h(React.Fragment, null,
    onClose && h('button', { type: 'button', className: 'aitable-nav-backdrop aitable-surface', hidden, 'data-compact': compact, tabIndex: -1, 'aria-label': copy('关闭表格导航遮罩', 'Dismiss table navigation'), onClick: onClose }),
    h('nav', { ref: panel, className: 'aitable-table-navigation aitable-surface', hidden, 'data-compact': compact, 'data-collapsible': collapsible, 'aria-label': copy('表格导航', 'Table navigation'), 'aria-busy': visible.loading, onKeyDown: navigationKeyDown },
      h('div', { className: 'aitable-nav-heading' }, h('div', null, h('span', null, copy('工作区', 'WORKSPACE')), h('strong', null, workspaceName || copy('我的工作区', 'My workspace'))),
        h('button', { type: 'button', className: 'aitable-nav-close', onClick: onClose, disabled: !onClose, 'aria-label': copy('收起表格导航', 'Close table navigation') }, h(WorkbenchIcon, { name: 'left' }))),
      h('label', { className: 'aitable-nav-search' }, h(WorkbenchIcon, { name: 'search' }),
        h('input', { type: 'search', className: 'aitable-table-search', 'aria-label': copy('搜索已加载表格', 'Search loaded tables'), placeholder: copy('搜索名称或业务描述…', 'Search name or description…'), value: visible.search,
          onChange: (event) => setState((previous) => previous.client === client ? { ...previous, search: event.target.value } : previous) })),
      h('button', { type: 'button', className: 'aitable-nav-create', onClick: onCreate, disabled: !onCreate }, h(WorkbenchIcon, { name: 'plus' }), h('span', null, copy('新建表格', 'Create table'))),
      h('div', { className: 'aitable-nav-scroll' },
        section(copy('收藏', 'Favorites'), byIds(visible.favorites), 'favorites', 'star'),
        section(copy('最近访问', 'Recent'), byIds(visible.recent), 'recent', 'recent'),
        section(search ? copy('搜索结果', 'Search results') : copy('全部表格', 'All tables'), visible.items.filter(matches), 'all', 'table')),
      showTabs && visible.opened.some((id) => catalog.has(id)) && h('div', { className: 'aitable-table-tabs', role: 'tablist', 'aria-label': copy('已打开表格', 'Open tables') },
        ...visible.opened.filter((id) => catalog.has(id)).map((id) => h('button', { key: id, type: 'button', role: 'tab', 'aria-selected': id === tableId, tabIndex: id === tableId ? 0 : -1, onClick: () => select(id), onKeyDown: tabKeyDown }, h(WorkbenchIcon, { name: 'table' }), h('span', null, catalog.get(id).name || id)))),
      h('footer', { className: 'aitable-nav-footer' }, copy('收藏与最近访问仅保留在当前会话中。', 'Favorites and recent visits stay in this session.'))));
}
