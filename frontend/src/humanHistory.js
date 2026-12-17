export function historyCandidates(history, actorId, sessionId) {
  const undo = [], redo = [];
  const chronological = [...history].sort((a, b) => (a.original_tx?.base_version || 0) - (b.original_tx?.base_version || 0));
  for (const entry of chronological) {
    const meta = entry.original_tx?.meta || entry.meta || {};
    if (meta.user_id !== actorId || meta.history_session_id !== sessionId) continue;
    if (meta.undo_of_transaction_id) {
      if (undo.at(-1)?.id === meta.undo_of_transaction_id) { undo.pop(); redo.push(entry); }
    } else if (meta.redo_of_transaction_id) {
      if (redo.at(-1)?.id === meta.redo_of_transaction_id) { redo.pop(); undo.push(entry); }
    } else { undo.push(entry); redo.length = 0; }
  }
  return { undo: undo.at(-1) || null, redo: redo.at(-1) || null };
}

// A successful proposal alone does not confirm a write.
export function isCommittedChange(response) {
  return response?.code === 0 && !response?.data?.error &&
    (response.data?.changeSet?.status === "committed" || Boolean(response.data?.appliedTx));
}
