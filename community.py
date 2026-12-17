"""Single-process local deployment. Configure stores before importing the API."""
import os
from pathlib import Path
import secrets
import sys

ROOT = Path(__file__).resolve().parent


def configure(data: Path):
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    url = os.getenv("PUBLIC_APP_URL", "http://127.0.0.1:8080")
    os.environ.update(
        AITABLE_ENV="development",
        AITABLE_DEPLOYMENT_MODE="saas",
        AITABLE_LOCAL_SIGNUP="true",
        SAAS_AUTH_ENABLED="true",
        TABLE_V2_AUTH_MODE="required",
        TABLE_V2_DEBUG_API_ENABLED="false",
        TABLE_V2_LEGACY_API_ENABLED="false",
        TABLE_V2_DIRECT_WRITE_MODE="disabled",
        TABLE_V2_ALLOWED_HOSTS="localhost,127.0.0.1",
        TABLE_V2_CORS_ORIGINS=url,
        GUEST_AGENT_ENABLED="false",
        PUBLIC_APP_URL=url,
        AITABLE_NATIVE_APP_URL=url,
        EXCEL_IMPORT_PLAN_STORE_BACKEND="sqlite",
        EXCEL_IMPORT_PLAN_DB_PATH=str(data / "excel_plans.sqlite3"),
        EXCEL_IMPORT_AUDIT_STORE_BACKEND="sqlite",
        EXCEL_IMPORT_AUDIT_DB_PATH=str(data / "excel_audit.sqlite3"),
        AITABLE_PREVIEW_SQLITE_PATH=str(data / "preview.sqlite3"),
    )
    for name in ("TABLE_V2_JWT_SECRET", "FORM_PUBLIC_TOKEN_SECRET"):
        path = data / name
        if not path.exists():
            with path.open("x") as output:
                output.write(secrets.token_urlsafe(48))
        value = path.read_text().strip()
        if len(value) < 32:
            raise RuntimeError(f"Invalid key file: {path}")
        os.environ[name] = value
    for store in ("SAAS", "TABLE_V2", "CHANGE_SET_V2", "WORKSPACE_V2",
                  "COLLABORATION_V2", "FORM_V2", "PRODUCT_AUDIT_V2", "TABLE_EVENT_V2"):
        os.environ[f"{store}_STORE_BACKEND"] = "sqlite"
        os.environ[f"{store}_SQLITE_PATH"] = str(data / f"{store.lower()}.sqlite3")
    os.environ.setdefault("TABLE_AGENT_ENABLED", "false")
    if os.environ["TABLE_AGENT_ENABLED"].lower() in {"true", "yes", "1", "on"}:
        for key in ("QWEN_API_KEY", "QWEN_BASE_URL", "QWEN_MODEL"):
            if not os.getenv(key, "").strip():
                raise RuntimeError(f"Set {key} before enabling the Agent")


def create_app():
    from fastapi.staticfiles import StaticFiles
    from starlette.exceptions import HTTPException
    from app.main import app

    class Workbench(StaticFiles):
        async def get_response(self, path, scope):
            try:
                return await super().get_response(path, scope)
            except HTTPException as error:
                if error.status_code != 404 or path.split("/")[0] in ("api", "internal", "assets"):
                    raise
                return await super().get_response("index.html", scope)

    app.mount("/", Workbench(directory=ROOT / "frontend/dist", html=True))
    return app


if __name__ == "__main__":
    configure(Path(os.getenv("AITABLE_DATA_DIR", ROOT / "data")).resolve())
    if sys.argv[1:] == ["mcp"]:
        if not os.getenv("AITABLE_MCP_ACTOR_USER_ID", "").strip():
            raise SystemExit("Set AITABLE_MCP_ACTOR_USER_ID to your local user ID")
        from app.mcp_server import main
        main()
    else:
        import uvicorn
        uvicorn.run(create_app(), host=os.getenv("AITABLE_BIND", "127.0.0.1"),
                    port=int(os.getenv("AITABLE_PORT", "8080")), access_log=False)
