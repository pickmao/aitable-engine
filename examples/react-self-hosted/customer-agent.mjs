// Replace this customer-owned module with your own Agent framework.
// This offline demonstration deliberately has no model key or network provider.
export async function run({ message, tableId, tools, signal, emit }) {
  const call = async (name, args) => {
    signal.throwIfAborted();
    const tool = tools.find(value => value.name === name);
    if (!tool) throw new Error(`Tool unavailable: ${name}`);
    return tool.execute(args, { signal });
  };
  const match = message.match(/(上调|增加|提高|下调|减少|降低)\s*(\d+(?:\.\d+)?)\s*%/);
  if (!match) {
    emit({ type: 'text_delta', text: '本地示例支持“报价上调 5%”或“报价下调 5%”。客户可以替换这个 Agent 模块。' });
    return;
  }
  emit({ type: 'progress', message: '正在通过授权工具读取报价…' });
  const description = await call('describe_table', { tableId });
  const column = description.columns.find(value => value.type === 'number');
  if (!column) throw new Error('No numeric column is available.');
  const page = await call('query_table_rows', {
    tableId, columns: [column.key], pageSize: 100, snapshotVersion: description.version,
  });
  if (page.nextCursor) throw new Error('The demonstration only supports one page. Replace it with your paginated Agent.');
  const factor = 1 + (/上调|增加|提高/.test(match[1]) ? 1 : -1) * Number(match[2]) / 100;
  const changes = page.rows.filter(row => typeof row.cells[column.key] === 'number').map(row => ({
    kind: 'setCell', rowId: row.id, columnKey: column.key,
    value: Math.round(row.cells[column.key] * factor * 100) / 100,
  }));
  if (!changes.length) throw new Error('No numeric values to change.');
  const proposal = await call('create_change_set', {
    tableId, baseVersion: page.snapshotVersion, changes, userIntent: message,
    idempotencyKey: `agent:${crypto.randomUUID()}`,
  });
  emit({ type: 'proposal', changeSetId: proposal.changeSetId });
  emit({ type: 'text_delta', text: '已生成报价调整提案。请查看真实差异并确认保存。' });
}
