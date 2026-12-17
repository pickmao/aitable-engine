import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { AITable } from '@aitable/react';
import { createClient, createHttpAgentTransport } from '@aitable/client';
import '@aitable/react/styles.css';
import './styles.css';

function App() {
  const [session, setSession] = useState<{ csrfToken: string }>();
  const [status, setStatus] = useState('正在连接客户服务…');
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/session', { signal: controller.signal, credentials: 'same-origin' })
      .then(async response => {
        if (!response.ok) throw new Error('客户登录会话不可用');
        return response.json();
      }).then(setSession).catch(error => { if (!controller.signal.aborted) setStatus(String(error.message)); });
    return () => controller.abort();
  }, []);
  const [clients, setClients] = useState<{
    client: ReturnType<typeof createClient>;
    agent: ReturnType<typeof createHttpAgentTransport>;
  }>();
  useEffect(() => {
    if (!session) return;
    const controller = new AbortController();
    const config = { credentials: 'same-origin' as const, getHeaders: async () => ({ 'X-CSRF-Token': session.csrfToken }) };
    const client = createClient({ ...config, baseUrl: '/api/aitable' });
    const agent = createHttpAgentTransport({ ...config, baseUrl: '/api/table-agent' });
    // 服务端负责租户隔离；这个公共 ID 可以在其他租户复用。
    (async () => {
      await client.getCapabilities({ signal: controller.signal });
      try { await client.getTable('demo-orders', { signal: controller.signal }); }
      catch (error) {
        if ((error as { code?: string }).code !== 'NOT_FOUND') throw error;
        await client.createTable({ tableId: 'demo-orders', table: {
          meta: { version: 'tablespec.v2', name: '客户自己的报价表', locale: 'zh-CN' },
          columns: [
            { id: 'c_supplier', key: 'supplier', title: '供应商', type: 'text' },
            { id: 'c_quote', key: 'quote', title: '报价', type: 'number' },
          ], columnOrder: ['c_supplier', 'c_quote'],
          rows: [
            { id: 'supplier_1', cells: { supplier: '供应商 A', quote: 100 } },
            { id: 'supplier_2', cells: { supplier: '供应商 B', quote: 200 } },
          ], summaries: [], version: 1,
        } }, { signal: controller.signal });
      }
      if (!controller.signal.aborted) {
        setClients({ client, agent }); setReady(true); setStatus('已连接客户表格服务');
      }
    })().catch(error => { if (!controller.signal.aborted) setStatus(String(error.message)); });
    return () => controller.abort();
  }, [session]);
  return <main className="example-workbench">
    {!ready && <section className="example-loading"><h1>AI 表格助手</h1><p role="status" data-testid="host-status">{status}</p></section>}
    {ready && clients && <AITable client={clients.client} tableId="demo-orders" agent={clients.agent}
      height="100dvh" title="AI 表格助手" workspaceName="演示工作区"
      headerActions={<>
        <details className="example-explanation"><summary>演示说明</summary><div>示例 Agent 支持“报价上调 5%”。修改先生成提案，确认后保存。数据库和 Agent 均可替换为你自己的服务。</div></details>
        <span className="example-status" role="status" data-testid="host-status">{status}</span>
      </>}
      onCommitted={receipt => setStatus(`已保存，版本 ${receipt.version}`)}
      onError={error => setStatus(error.message)} />}
  </main>;
}
createRoot(document.getElementById('root')!).render(<App />);
