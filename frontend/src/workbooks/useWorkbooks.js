import { useEffect, useMemo, useState } from "react";
import { request, requestBlob } from "../api.js";
import { formulaLookup, getWorkbooks, workbookClient, workbookError } from "./client.js";

const client = workbookClient(request, requestBlob);

export function useWorkbooks({ workspaceId, identity, enabled, tableId, currentVersion, refreshKey }) {
  const scope = enabled && workspaceId ? JSON.stringify([identity, workspaceId]) : "";
  const files = useMemo(() => new Map(), [scope]);
  const [listing, setListing] = useState(null);
  const [inspection, setInspection] = useState(null);
  const [revision, setRevision] = useState(0);
  const refresh = () => setRevision((value) => value + 1);

  useEffect(() => {
    setListing(null);
    setInspection(null);
    return () => files.clear();
  }, [files]);

  useEffect(() => {
    if (!scope) return;
    let valid = true;
    client.list(workspaceId).then((response) => {
      if (valid) setListing({ scope, enabled: response.enabled, items: getWorkbooks(response) });
    }).catch(() => { if (valid) setListing(null); });
    return () => { valid = false; };
  }, [scope, workspaceId, revision, refreshKey]);

  const items = listing?.scope === scope ? listing.items : [];
  const active = items.find((book) => book.sheets.some((sheet) => sheet.tableId === tableId));
  const id = active?.workbookId;
  const version = JSON.stringify([scope, id, tableId, currentVersion, revision, refreshKey]);

  useEffect(() => {
    if (!id) return;
    let valid = true;
    const timer = setTimeout(() => {
      client.inspect(id).then((result) => {
        if (valid) setInspection({ version, result });
      }).catch((error) => { if (valid) setInspection({ version, result: { message: error.message } }); });
    }, 250);
    return () => { valid = false; clearTimeout(timer); };
  }, [id, version]);

  const result = inspection?.version === version ? inspection.result : null;
  const formula = useMemo(() => formulaLookup(result?.sheets?.find((sheet) => sheet.tableId === tableId)), [result, tableId]);
  return {
    formula,
    enabled: listing?.scope === scope && listing.enabled,
    items, active, refresh,
    report: result?.sheets ? result : null,
    failure: result && !result.sheets ? workbookError(result, "Excel") : null,
    remember(bookId, file) {
      files.set(bookId, file);
      refresh();
    },
    async rename(name) {
      const response = await client.rename(id, name);
      if (response.detail || response.error || response.code > 0) throw new Error(workbookError(response, "Excel"));
      refresh();
    },
    file: files.get(id),
    async download(file) {
      const artifact = await client.export(id, file);
      files.set(id, file);
      return artifact;
    },
  };
}
