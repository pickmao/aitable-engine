import { isCommittedChange } from "./humanHistory.js";

// Keep the same proposal identity after a lost response. Retry first reads its
// server status; it never silently creates a second logical transaction.
export async function submitReviewedChange({ pending, key, payload, create, get, review, commit, getTable, context }) {
  const retry = pending.current;
  if (retry && retry.key !== key) throw new Error("unresolved_submission");
  if (!retry) pending.current = { key, payload, context };
  const request = pending.current;
  let response;
  if (retry) {
    response = await get(request.payload.id);
    if (response?.data?.error?.type === "not_found") response = await create(request.payload);
  } else response = await create(request.payload);
  const valid = (value) => value?.code === 0 && !value?.data?.error;
  if (valid(response) && !isCommittedChange(response)) {
    const cs = response.data?.changeSet;
    if (!cs?.changeSetId) throw new Error("missing_change_set_id");
    if (["approved", "committing"].includes(cs.status)) response = await commit(cs.changeSetId, { txId: request.payload.txId });
    else if (["awaiting_approval", "awaiting_agent_review"].includes(cs.status)) response = await review(cs.changeSetId, { action: "approve", reviewerType: "user", commitAfterApproval: true });
  }
  if (!isCommittedChange(response)) {
    // A definite server rejection can be re-proposed after correcting the input.
    if (!valid(response) || ["failed", "conflicted", "cancelled", "rejected", "rejected_by_policy"].includes(response?.data?.changeSet?.status)) pending.current = null;
    return response?.code !== 0 ? response : { ...response, code: 1, message: response?.message || "The change has not been committed." };
  }
  pending.current = null;
  if (!response.data.table) {
    try {
      const loaded = await getTable();
      if (valid(loaded) && loaded.data?.table) response = { ...response, data: { ...response.data, table: loaded.data.table, appliedTx: response.data.appliedTx || response.data.changeSet?.appliedTx } };
      else response = { ...response, data: { ...response.data, refreshWarning: loaded?.message || "Table refresh failed." } };
    } catch (failure) { response = { ...response, data: { ...response.data, refreshWarning: failure.message } }; }
  }
  return response;
}
