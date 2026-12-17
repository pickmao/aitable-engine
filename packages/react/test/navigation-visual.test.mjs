import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { JSDOM } from 'jsdom';

const dom = new JSDOM('<!doctype html><html><head></head><body></body></html>', { url: 'http://customer.local/' });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
Object.defineProperty(globalThis, 'navigator', { value: dom.window.navigator, configurable: true });
globalThis.HTMLElement = dom.window.HTMLElement;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const { default: React, act } = await import('react');
const { createRoot } = await import('react-dom/client');
const { default: TableNavigation } = await import('../TableNavigation.js');
const h = React.createElement;

const orders = { tableId: 'orders', name: 'Customer orders', description: 'Customer order tracking', workspaceId: 'customer-workspace' };
const inventory = { tableId: 'inventory', name: 'Stock', description: 'Warehouse inventory', workspaceId: 'customer-workspace' };
const client = () => ({ async listTables() { return { items: [orders, inventory], total: 2 }; } });
async function mount(props) {
  const element = document.createElement('div');
  element.className = 'aitable-host';
  document.body.append(element);
  const root = createRoot(element);
  await act(async () => root.render(h(TableNavigation, props)));
  return { element, async update(next) { await act(async () => root.render(h(TableNavigation, next))); }, async close() { await act(async () => root.unmount()); element.remove(); } };
}
async function click(element) {
  assert.ok(element, 'Expected a button');
  await act(async () => element.dispatchEvent(new window.MouseEvent('click', { bubbles: true })));
}
async function keydown(element, key, options = {}) {
  assert.ok(element, 'Expected a keyboard target');
  const event = new window.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...options });
  await act(async () => element.dispatchEvent(event));
  return event;
}

test('navigation presents the original workspace hierarchy and functional create and star controls', async () => {
  let creates = 0;
  const view = await mount({ client: client(), tableId: 'orders', locale: 'en', workspaceName: 'Customer workspace', onCreate: () => { creates += 1; } });
  try {
    const heading = view.element.querySelector('.aitable-nav-heading');
    assert.equal(heading.querySelector('span').textContent, 'WORKSPACE');
    assert.equal(heading.querySelector('strong').textContent, 'Customer workspace');
    assert.ok(heading.querySelector('[aria-label="Close table navigation"] svg'));
    assert.ok(view.element.querySelector('.aitable-nav-search > svg'));
    assert.equal(view.element.querySelector('[aria-label="Search loaded tables"]').type, 'search');
    assert.equal(view.element.querySelectorAll('[data-navigation-section] h3 > svg').length, 3);
    assert.equal(view.element.querySelector('.aitable-nav-count').textContent, '2');
    assert.equal(view.element.querySelectorAll('[data-navigation-section="all"] .aitable-nav-select svg').length, 2);
    assert.equal(view.element.querySelector('[data-navigation-section="all"] .is-current [data-table-target]').dataset.tableTarget, 'orders');
    const create = view.element.querySelector('.aitable-nav-create');
    assert.equal(create.disabled, false);
    assert.equal(create.textContent, 'Create table');
    assert.ok(create.querySelector('svg'));
    await click(create);
    assert.equal(creates, 1);
    const star = view.element.querySelector('[data-navigation-section="all"] [data-table-target="orders"] + button');
    assert.equal(star.getAttribute('aria-pressed'), 'false');
    assert.equal(star.querySelector('svg').getAttribute('fill'), 'none');
    await click(star);
    assert.equal(star.getAttribute('aria-pressed'), 'true');
    assert.equal(star.querySelector('svg').getAttribute('fill'), 'currentColor');
    assert.match(view.element.querySelector('[data-navigation-section="favorites"]').textContent, /Customer orders/);
    assert.match(view.element.querySelector('footer').textContent, /in this session/);
  } finally { await view.close(); }
});

test('the shell can own table tabs while navigation returns authorized selection metadata', async () => {
  const selected = [];
  const props = { client: client(), tableId: 'orders', locale: 'en', showTabs: false, onSelect: (...args) => selected.push(args) };
  const view = await mount(props);
  try {
    assert.equal(view.element.querySelector('[role="tablist"]'), null);
    await click(view.element.querySelector('[data-navigation-section="all"] [data-table-target="inventory"]'));
    assert.deepEqual(selected, [['inventory', inventory]]);
    assert.match(view.element.querySelector('[data-navigation-section="recent"]').textContent, /Stock/);
    assert.equal(view.element.querySelector('[role="tablist"]'), null);
    const { showTabs, ...defaults } = props;
    await view.update(defaults);
    assert.equal(view.element.querySelector('[role="tablist"]').getAttribute('aria-label'), 'Open tables');
    assert.equal(view.element.querySelectorAll('[role="tab"]').length, 2);
    assert.equal(view.element.querySelector('[role="tab"][aria-selected="true"]').textContent, 'Customer orders');
  } finally { await view.close(); }
});

test('unprovided create and close actions remain disabled', async () => {
  const view = await mount({ client: client(), locale: 'en' });
  try {
    assert.equal(view.element.querySelector('.aitable-nav-create').disabled, true);
    assert.equal(view.element.querySelector('[aria-label="Close table navigation"]').disabled, true);
    assert.equal(view.element.querySelector('.aitable-nav-backdrop'), null);
  } finally { await view.close(); }
});

test('mobile navigation closes from its icon, Escape, or backdrop and wraps keyboard focus', async () => {
  let closes = 0;
  const previous = window.matchMedia;
  window.matchMedia = (query) => ({ matches: query === '(max-width: 1080px)' });
  const view = await mount({ client: client(), tableId: 'orders', locale: 'en', onClose: () => { closes += 1; }, onCreate() {} });
  try {
    const nav = view.element.querySelector('nav');
    const close = nav.querySelector('[aria-label="Close table navigation"]');
    const backdrop = view.element.querySelector('[aria-label="Dismiss table navigation"]');
    assert.equal(backdrop.tabIndex, -1);
    await click(close);
    await keydown(nav.querySelector('input'), 'Escape');
    await click(backdrop);
    assert.equal(closes, 3);
    const controls = [...nav.querySelectorAll('button:not(:disabled):not([tabindex="-1"]), input:not(:disabled)')];
    const first = controls[0];
    const last = controls.at(-1);
    last.focus();
    assert.equal((await keydown(last, 'Tab')).defaultPrevented, true);
    assert.equal(document.activeElement, first);
    assert.equal((await keydown(first, 'Tab', { shiftKey: true })).defaultPrevented, true);
    assert.equal(document.activeElement, last);
    window.matchMedia = () => ({ matches: false });
    assert.equal((await keydown(last, 'Tab')).defaultPrevented, false);
  } finally { await view.close(); window.matchMedia = previous; }
});

test('hiding and reopening navigation preserves favorites, recent tables, and the loaded catalog', async () => {
  let reads = 0;
  const customer = { async listTables() { reads += 1; return { items: [orders, inventory], total: 2 }; } };
  const props = { client: customer, tableId: 'orders', locale: 'en', onClose() {}, showTabs: false };
  const view = await mount(props);
  try {
    await click(view.element.querySelector('[data-navigation-section="all"] [aria-label="Favorite Customer orders"]'));
    await click(view.element.querySelector('[data-navigation-section="all"] [data-table-target="inventory"]'));
    await view.update({ ...props, hidden: true });
    assert.equal(view.element.querySelector('nav').hidden, true);
    assert.equal(view.element.querySelector('.aitable-nav-backdrop').hidden, true);
    await view.update({ ...props, hidden: false });
    assert.equal(view.element.querySelector('nav').hidden, false);
    assert.match(view.element.querySelector('[data-navigation-section="favorites"]').textContent, /Customer orders/);
    const recent = [...view.element.querySelectorAll('[data-navigation-section="recent"] [data-table-target]')].map((node) => node.dataset.tableTarget);
    assert.deepEqual(recent, ['inventory', 'orders']);
    assert.equal(reads, 1);
  } finally { await view.close(); }
});

test('compact embedded navigation focuses on open, restores its opener, and never traps focus while hidden', async () => {
  const previous = window.matchMedia;
  window.matchMedia = () => ({ matches: false });
  const opener = document.createElement('button'); opener.textContent = 'Open customer tables'; document.body.append(opener); opener.focus();
  const style = document.createElement('style'); style.textContent = await readFile(new URL('../navigation.css', import.meta.url), 'utf8'); document.head.append(style);
  let closes = 0;
  const props = { client: client(), tableId: 'orders', locale: 'en', hidden: true, compact: true, onClose() { closes += 1; } };
  const view = await mount(props);
  try {
    const nav = view.element.querySelector('nav'), backdrop = view.element.querySelector('.aitable-nav-backdrop');
    assert.equal(document.activeElement, opener);
    assert.equal(nav.dataset.compact, 'true');
    assert.equal(backdrop.dataset.compact, 'true');
    assert.equal(window.getComputedStyle(nav).display, 'none');
    assert.equal(window.getComputedStyle(backdrop).display, 'none');
    await view.update({ ...props, hidden: false });
    assert.equal(document.activeElement, nav.querySelector('input'));
    assert.equal(window.getComputedStyle(nav).position, 'absolute');
    assert.equal(window.getComputedStyle(backdrop).position, 'absolute');
    assert.equal(window.getComputedStyle(nav).height, '100%');
    const controls = [...nav.querySelectorAll('button:not(:disabled):not([tabindex="-1"]), input:not(:disabled)')];
    const last = controls.at(-1); last.focus();
    assert.equal((await keydown(last, 'Tab')).defaultPrevented, true);
    assert.equal(document.activeElement, controls[0]);
    await click(nav.querySelector('[aria-label="Close table navigation"]'));
    await view.update(props);
    assert.equal(document.activeElement, opener);
    assert.equal(window.getComputedStyle(nav).display, 'none');
    assert.equal(window.getComputedStyle(backdrop).display, 'none');
    assert.equal((await keydown(last, 'Tab')).defaultPrevented, false);
    assert.equal((await keydown(last, 'Escape')).defaultPrevented, false);
    assert.equal(document.activeElement, opener);
    assert.equal(closes, 1);
  } finally { await view.close(); opener.remove(); style.remove(); window.matchMedia = previous; }
});

test('navigation without a close action stays inline in narrow containers and leaves outside focus usable', async () => {
  const previous = window.matchMedia;
  window.matchMedia = () => ({ matches: true });
  const opener = document.createElement('button'); opener.textContent = 'Customer control'; document.body.append(opener); opener.focus();
  const style = document.createElement('style'); style.textContent = await readFile(new URL('../navigation.css', import.meta.url), 'utf8'); document.head.append(style);
  const props = { client: client(), tableId: 'orders', locale: 'en', compact: true };
  const view = await mount(props);
  try {
    const nav = view.element.querySelector('nav');
    assert.equal(nav.dataset.collapsible, 'false');
    assert.equal(view.element.querySelector('.aitable-nav-backdrop'), null);
    assert.equal(nav.querySelector('[aria-label="Close table navigation"]').disabled, true);
    assert.equal(document.activeElement, opener);
    const computed = window.getComputedStyle(nav);
    assert.equal(computed.position, 'static');
    assert.equal(computed.width, '224px');
    assert.equal(computed.height, 'auto');
    assert.equal(computed.boxShadow, 'none');
    const last = [...nav.querySelectorAll('button:not(:disabled):not([tabindex="-1"]), input:not(:disabled)')].at(-1);
    last.focus();
    assert.equal((await keydown(last, 'Tab')).defaultPrevented, false);
    await view.update({ ...props, hidden: true });
    assert.equal(window.getComputedStyle(nav).display, 'none');
  } finally { await view.close(); opener.remove(); style.remove(); window.matchMedia = previous; }
});

test('navigation styling stays scoped and preserves the original dimensions', async () => {
  const navigationCss = await readFile(new URL('../navigation.css', import.meta.url), 'utf8');
  const legacyCss = (await readFile(new URL('../styles.css', import.meta.url), 'utf8')).replace(/@import[^;]*;/g, '');
  for (const match of navigationCss.matchAll(/([^{}]+)\{/g)) {
    const selector = match[1].trim();
    if (selector.startsWith('@')) continue;
    for (const part of selector.split(',')) assert.match(part, /\.aitable-(?:host|surface)(?=[\s.:#\[]|$)/, `Unscoped selector: ${part}`);
  }
  assert.match(navigationCss, /@media\s*\(max-width:\s*1080px\)/);
  assert.match(navigationCss, /position:\s*absolute[^}]*width:\s*min\(300px,\s*86%\)/);
  const style = document.createElement('style');
  style.textContent = `${legacyCss}\n${navigationCss}`;
  document.head.append(style);
  const view = await mount({ client: client(), tableId: 'orders', locale: 'en', onCreate() {}, onClose() {}, showTabs: false });
  try {
    const nav = window.getComputedStyle(view.element.querySelector('nav'));
    assert.equal(nav.width, '224px');
    assert.equal(nav.padding, '0px');
    assert.equal(nav.backgroundColor, 'rgb(248, 250, 252)');
    assert.equal(nav.borderRadius, '0');
    const create = window.getComputedStyle(view.element.querySelector('.aitable-nav-create'));
    assert.equal(create.backgroundColor, 'rgb(37, 99, 235)');
    assert.equal(create.color, 'rgb(255, 255, 255)');
    assert.equal(window.getComputedStyle(view.element.querySelector('.aitable-nav-search input')).margin, '0px');
    assert.equal(window.getComputedStyle(view.element.querySelector('.aitable-nav-table-name strong')).fontSize, '12px');
    assert.equal(window.getComputedStyle(view.element.querySelector('.aitable-nav-backdrop')).display, 'none');
  } finally { await view.close(); style.remove(); }
});
