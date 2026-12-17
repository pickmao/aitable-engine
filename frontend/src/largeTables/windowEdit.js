import { request, acquireTableEditLeaseV2, getTableEditLeaseV2, releaseTableEditLeaseV2 } from "../api.js";
import { isEnvelopeSuccess, readEnvelope } from "../appRuntime.js";

function leaseState(json) {
  const envelope = readEnvelope(json);
  if (!isEnvelopeSuccess(envelope) || !envelope.data) throw new Error(envelope.message || "Edit lease unavailable");
  return envelope.data;
}

export async function prepareWindowEdit(id, payload) {
  const state = leaseState(await getTableEditLeaseV2(id));
  if (state.actorRole === "viewer" || state.canEdit === false) throw new Error("只读 / Read only");
  let owned;
  const release = async () => {
    if (owned) await releaseTableEditLeaseV2(id, owned).catch(() => {});
  };
  try {
    if (state.required) {
      const lease = state.heldByMe ? state.lease : (owned = leaseState(await acquireTableEditLeaseV2(id)).lease);
      if (!lease?.leaseId || lease.fencingToken == null) throw new Error("无法取得编辑权 / Edit lease unavailable");
      payload = { ...payload, editLease: { leaseId: lease.leaseId, fencingToken: lease.fencingToken } };
    }
    const preview = await post(id, "", payload);
    if (!preview.changeSetId || preview.baseVersion !== payload.baseVersion) throw new Error("预览失效 / Preview unavailable");
    return { ...preview, release };
  } catch (error) {
    await release();
    throw error;
  }
}

export async function commitWindowEdit(id, preview) {
  const result = await post(id, "/" + encodeURIComponent(preview.changeSetId) + "/confirm", { baseVersion: preview.baseVersion });
  if (result.version == null) throw new Error("请刷新核实 / Refresh to verify");
  return result.version;
}

async function post(id, suffix, payload) {
  const result = await request("/api/v2/table/" + encodeURIComponent(id) + "/window-edits" + suffix,
    { method: "POST", body: JSON.stringify(payload) });
  if (result.detail || result.error || result.code) {
    throw new Error(result.detail?.message || result.message || result.error?.message || String(result.detail));
  }
  return result;
}

export function canEditCell(summary, column, cell) {
  return summary.canEdit && !column?.readonly && !cell.readonly && !!cell.columnKey && Object.hasOwn(cell, "raw")
    && ["text", "number", "boolean"].includes(column?.type);
}
