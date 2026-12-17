"""Smoke test against a running local community instance (creates two accounts)."""
from io import BytesIO
import json
from pathlib import Path
import secrets
import sys
from urllib.parse import urlparse

import httpx
from openpyxl import load_workbook


def check(base):
    if urlparse(base).hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("Use a local test instance")
    with httpx.Client(base_url=base, timeout=30, trust_env=False) as client:
        for path in ("/", "/login", "/embed"):
            response = client.get(path)
            assert response.status_code == 200 and 'id="root"' in response.text, path
        client.get("/api/health/ready").raise_for_status()
        assert client.get("/api/v2/workspaces").status_code in (401, 403)

        def post(path, body, headers=None):
            response = client.post(path, json=body, headers=headers)
            assert response.is_success, (path, response.status_code, response.text[:300])
            result = response.json()
            assert result["code"] == 0, result.get("message")
            return result["data"]

        def account():
            credentials = {"email": secrets.token_hex(8) + "@example.com",
                           "password": secrets.token_urlsafe(18)}
            post("/api/auth/register", dict(credentials, displayName="Local Test"))
            session = post("/api/auth/login", credentials)
            return {"Authorization": "Bearer " + session["accessToken"]}, session["workspaceId"]

        owner, workspace = account()
        other, _ = account()
        document = Path(__file__).parent / "fixtures/ops_cases/sample_table.json"
        table_id = "tbl_" + secrets.token_hex(8)
        post("/api/v2/table/bootstrap", {"workspaceId": workspace, "tableId": table_id,
             "table": json.loads(document.read_text(encoding="utf-8"))}, owner)
        path = "/api/v2/tables?workspaceId=" + workspace
        tables = client.get(path, headers=owner).json()["data"]["tables"]
        assert table_id in {t["tableId"] for t in tables}
        response = client.get(path, headers=other)
        assert response.json()["code"] != 0 and table_id not in response.text
        table = "/api/v2/table/" + table_id
        assert client.get(table, headers=other).status_code == 403
        export = client.get(table + "/export.xlsx", headers=owner)
        assert export.status_code == 200 and export.content.startswith(b"PK")
        plan = client.post("/api/v2/table/import/excel/preflight", headers=owner,
                           files={"file": ("sample.xlsx", export.content)},
                           data={"workspaceId": workspace, "sheetSelectionConfirmed": "true",
                                 "sheetNames": load_workbook(BytesIO(export.content)).sheetnames[0]})
        assert plan.status_code == 200 and plan.json()["code"] == 0, plan.text[:250]
        assert client.get(table, headers=owner).json()["code"] == 0
        assert client.get("/api/v2/agent/runtime", headers=owner).status_code == 503
        print("OK: SPA, readiness, auth, table creation, Excel export and import preflight, isolation, agent disabled")
        return table, owner


if __name__ == "__main__":
    check(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080")
