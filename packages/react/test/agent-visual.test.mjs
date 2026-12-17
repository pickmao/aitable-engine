import assert from 'node:assert/strict';
import test from 'node:test';
import { JSDOM } from 'jsdom';

const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'http://customer.local/' });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
Object.defineProperty(globalThis, 'navigator', { value: dom.window.navigator, configurable: true });
globalThis.HTMLElement = dom.window.HTMLElement;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const { default: React, act } = await import('react');
const { createRoot } = await import('react-dom/client');
const { AgentPanel } = await import('../AgentPanel.js');
const h = React.createElement;

async function mount(props) {
  const element = document.createElement('div'); document.body.append(element);
  const root = createRoot(element);
  await act(async () => root.render(h(AgentPanel, props)));
  return { element, async update(next) { await act(async () => root.render(h(AgentPanel, next))); }, async close() { await act(async () => root.unmount()); element.remove(); } };
}
const namedButton = (element, name) => [...element.querySelectorAll('button')].find((button) => button.textContent === name);
async function click(button) { assert.ok(button, 'Expected button exists'); await act(async () => button.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))); }
async function input(element, value) {
  const field = element.querySelector('textarea');
  await act(async () => { Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(field, value); field.dispatchEvent(new window.Event('input', { bubbles: true })); });
  return field;
}
async function key(field, options) {
  const event = new window.KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: 'Enter', ...options });
  await act(async () => field.dispatchEvent(event));
  return event;
}
function transport() {
  const calls = [];
  const agent = {
    async start(request, options) { calls.push({ request, options }); return { runId: `run-${calls.length}`, conversationId: 'customer-conversation' }; },
    async *events(runId) {
      yield { runId, eventId: '1', type: 'text_delta', text: `Reply ${runId}` };
      yield { runId, eventId: '2', type: 'completed' };
    },
    async get(runId) { return { runId, status: 'completed', changeSetIds: [] }; },
  };
  return { calls, agent };
}
const propsFor = (agent) => ({ client: {}, agent, tableId: 'orders', tableName: 'Customer quotes', workspaceName: 'Demo workspace', snapshotVersion: 4, selection: { rowIds: ['r1', 'r2'], columnKeys: ['price'] }, locale: 'en' });

test('chat shows real table context and suggestions only fill the labelled composer', async () => {
  const { agent, calls } = transport(); let closed = 0;
  const view = await mount({ ...propsFor(agent), onClose: () => { closed += 1; } });
  try {
    assert.equal(view.element.querySelector('section').getAttribute('aria-label'), 'Your Agent');
    assert.equal(view.element.querySelector('h3').textContent, 'Chat');
    assert.match(view.element.querySelector('.aitable-agent-context').textContent, /Demo workspace \/ Customer quotes/);
    assert.match(view.element.querySelector('.aitable-agent-selection').textContent, /2 rows × 1 columns/);
    const field = view.element.querySelector('textarea');
    assert.equal(field.getAttribute('aria-label'), 'Message');
    assert.equal(view.element.querySelector('label').htmlFor, field.id);
    const suggestions = view.element.querySelectorAll('.aitable-agent-suggestions > button');
    assert.equal(suggestions.length, 3);
    await click(suggestions[1]);
    assert.equal(field.value, 'Explain the contents of the current selection');
    assert.equal(document.activeElement, field);
    assert.equal(calls.length, 0);
    await click(view.element.querySelector('[aria-label="Hide AI assistant"]'));
    assert.equal(closed, 1);
    assert.equal(view.element.querySelectorAll('.aitable-agent-message-user').length, 0);
  } finally { await view.close(); }
});

test('Enter sends, while Shift+Enter and Chinese input composition do not submit', async () => {
  const { agent, calls } = transport();
  const view = await mount({ ...propsFor(agent), locale: 'zh-CN' });
  try {
    const field = await input(view.element, '分析报价');
    assert.equal(field.getAttribute('aria-label'), '消息');
    assert.equal((await key(field, { shiftKey: true })).defaultPrevented, false);
    assert.equal((await key(field, { isComposing: true })).defaultPrevented, false);
    await act(async () => field.dispatchEvent(new window.CompositionEvent('compositionstart', { bubbles: true })));
    assert.equal((await key(field)).defaultPrevented, false);
    assert.equal(calls.length, 0);
    await act(async () => field.dispatchEvent(new window.CompositionEvent('compositionend', { bubbles: true })));
    assert.equal((await key(field, { keyCode: 229 })).defaultPrevented, false);
    assert.equal(calls.length, 0);
    assert.equal((await key(field)).defaultPrevented, true);
    assert.equal(calls.length, 1);
    assert.equal(calls[0].request.message, '分析报价');
    assert.equal(view.element.querySelector('.aitable-agent-user-text').textContent, '分析报价');
    assert.equal(field.value, '');
  } finally { await view.close(); }
});

test('completed turns preserve real user messages and replies in the same customer conversation', async () => {
  const { agent, calls } = transport();
  const view = await mount(propsFor(agent));
  try {
    await input(view.element, 'First question'); await click(namedButton(view.element, 'Send'));
    await input(view.element, 'Second question'); await click(namedButton(view.element, 'Send'));
    assert.deepEqual([...view.element.querySelectorAll('.aitable-agent-user-text')].map((node) => node.textContent), ['First question', 'Second question']);
    assert.deepEqual([...view.element.querySelectorAll('.aitable-agent-text')].map((node) => node.textContent), ['Reply run-1', 'Reply run-2']);
    assert.equal(calls[0].request.conversationId, undefined);
    assert.equal(calls[1].request.conversationId, 'customer-conversation');
    assert.deepEqual(calls[0].request.selection, { rowIds: ['r1', 'r2'], columnKeys: ['price'] });
    assert.equal('rows' in calls[0].request, false);
    assert.equal(view.element.querySelector('.aitable-agent-suggestions'), null);
  } finally { await view.close(); }
});

test('lost start response retries with the same key and does not duplicate the user bubble', async () => {
  const { agent } = transport(); const starts = []; let lose = true;
  agent.start = async (request, options) => {
    starts.push({ request, options });
    if (lose) { lose = false; throw Object.assign(new Error('Response lost'), { code: 'NETWORK_ERROR', retryable: true }); }
    return { runId: 'run-1', conversationId: 'customer-conversation' };
  };
  const props = propsFor(agent); const view = await mount(props);
  try {
    await input(view.element, 'One request'); await click(namedButton(view.element, 'Send'));
    assert.match(view.element.querySelector('[role=alert]').textContent, /Response lost/);
    await view.update({ ...props, selection: { rowIds: ['other'], columnKeys: ['note'] } });
    await click(namedButton(view.element, 'Send'));
    assert.equal(starts.length, 2);
    assert.equal(starts[0].options.idempotencyKey, starts[1].options.idempotencyKey);
    assert.deepEqual(starts[1].request.selection, props.selection);
    assert.equal(view.element.querySelectorAll('.aitable-agent-message-user').length, 1);
    assert.equal(view.element.querySelector('[role=alert]'), null);
  } finally { await view.close(); }
});

test('switching table, client, or Agent clears both the conversation and unsent draft', async () => {
  let current = propsFor(transport().agent);
  const view = await mount(current);
  try {
    for (const change of [{ tableId: 'another' }, { client: {} }, { agent: transport().agent }]) {
      await input(view.element, 'Private question'); await click(namedButton(view.element, 'Send'));
      await input(view.element, 'Private draft');
      current = { ...current, ...change };
      await view.update(current);
      assert.equal(view.element.querySelectorAll('.aitable-agent-message-user').length, 0);
      assert.equal(view.element.querySelector('.aitable-agent-text'), null);
      assert.equal(view.element.querySelector('textarea').value, '');
      assert.doesNotMatch(view.element.textContent, /Private question|Private draft|Reply run/);
    }
  } finally { await view.close(); }
});

test('a stale stream cannot add text or proposal cards after the customer scope changes', async () => {
  let release, oldSignal;
  const wait = new Promise((resolve) => { release = resolve; });
  const oldAgent = {
    async start() { return { runId: 'old-run', conversationId: 'old-conversation' }; },
    async *events(_id, { signal }) {
      oldSignal = signal;
      yield { runId: 'old-run', eventId: '1', type: 'text_delta', text: 'Old private reply' };
      await wait;
      yield { runId: 'old-run', eventId: '2', type: 'text_delta', text: 'Late private reply' };
      yield { runId: 'old-run', eventId: '3', type: 'proposal', changeSetId: 'private-proposal' };
    },
  };
  const view = await mount(propsFor(oldAgent));
  try {
    await input(view.element, 'Private question'); await click(namedButton(view.element, 'Send'));
    const next = transport();
    await view.update(propsFor(next.agent));
    assert.equal(oldSignal.aborted, true);
    await input(view.element, 'New question'); await click(namedButton(view.element, 'Send'));
    await act(async () => { release(); await wait; });
    assert.doesNotMatch(view.element.textContent, /Old private|Late private|private-proposal|Private question/);
    assert.equal(view.element.querySelector('.aitable-agent-user-text').textContent, 'New question');
    assert.equal(view.element.querySelector('.aitable-agent-text').textContent, 'Reply run-1');
  } finally { release(); await view.close(); }
});
