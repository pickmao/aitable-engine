import { useEffect, useState } from "react";

const toolLabels = {
  get_table_summary: ["正在读取表格结构", "Reading table structure"],
  get_table_window: ["正在读取表格数据", "Reading table data"],
  preview_table_change: ["正在生成变更预览", "Preparing change preview"],
  list_tables: ["正在查找表格", "Finding tables"],
  create_table: ["正在创建表格", "Creating table"],
  switch_table: ["正在切换表格", "Switching table"],
};

export default function AgentProgress({ progress, lang }) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const tick = () => setElapsed(Math.floor((Date.now() - progress.startedAt) / 1000));
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [progress.startedAt]);
  const zh = lang === "zh";
  const labels = {
    started: ["正在连接 AI", "Connecting to AI"],
    thinking: ["正在分析请求", "Analyzing your request"],
    writing: ["正在生成回复", "Writing reply"],
    retrying: ["正在重新连接模型", "Reconnecting to model"],
    finishing: ["正在整理结果", "Preparing results"],
    tool: toolLabels[progress.tool] || ["正在处理表格任务", "Working on table task"],
  };
  const label = (labels[progress.phase] || labels.thinking)[zh ? 0 : 1];
  return <article className="user-message from-agent agent-progress" aria-busy="true">
    <strong>AI</strong>
    <div className="agent-progress-status" role="status">
      <span className="agent-progress-dot" />{label} · {elapsed}{zh ? " 秒" : "s"}
    </div>
    {progress.text ? <div className="agent-stream-text">{progress.text}</div> : null}
    {elapsed >= 20 ? <small>{zh ? "任务仍在处理中，结果会实时显示。" : "Still working. Results will appear as they arrive."}</small> : null}
  </article>;
}
