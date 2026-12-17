# Embed AITable in your own React application

This example runs the SDK against a **separate developer-mode API**. It delegates authentication to a Node host and uses a local sample agent. The standalone community web app uses a different login flow.

## Build from the repository root

Use Node.js 22.22 or newer and npm 10. Install the Python server dependencies described in the [root README](../../README.md) and the PostgreSQL driver `psycopg2-binary` before starting the API.

```sh
npm ci
npm run test:packages
npm run test:developer-host
npm run typecheck:developer
npm run build:developer
npm run pack:developer
```

The last command creates local tarballs under `outputs/npm` for [React](../../packages/react), the [HTTP client](../../packages/client) and [agent tools](../../packages/agent-tools).

## Try the local integration

Use a fresh PostgreSQL database for development. In Bash, set `TABLE_V2_POSTGRES_DSN` to its connection string and run the following from the repository root. Keep the server-side secrets out of browser bundles and source control.

```bash
export TABLE_V2_POSTGRES_DSN="${TABLE_V2_POSTGRES_DSN:?Set a disposable PostgreSQL DSN}"
export AITABLE_ENV=production AITABLE_DEPLOYMENT_MODE=developer
export TABLE_V2_AUTH_MODE=required TABLE_V2_DIRECT_WRITE_MODE=disabled
export TABLE_V2_CORS_ORIGINS=http://127.0.0.1:9031 TABLE_V2_ALLOWED_HOSTS=localhost,127.0.0.1
export SAAS_AUTH_ENABLED=false SAAS_REGISTRATION_ENABLED=false
export TABLE_AGENT_ENABLED=false GUEST_AGENT_ENABLED=false
export TABLE_V2_DEBUG_API_ENABLED=false TABLE_V2_LEGACY_API_ENABLED=false
for key in AITABLE_DEVELOPER_JWT_SECRET TABLE_V2_JWT_SECRET FORM_PUBLIC_TOKEN_SECRET AITABLE_HEADLESS_CURSOR_SECRET; do
  export "$key=$(python -c 'import secrets; print(secrets.token_hex(32))')"
done
for store in TABLE_V2 CHANGE_SET_V2 WORKSPACE_V2 COLLABORATION_V2 FORM_V2 EXCEL_IMPORT_PLAN EXCEL_IMPORT_AUDIT PRODUCT_AUDIT_V2 TABLE_EVENT_V2; do
  export "${store}_STORE_BACKEND=postgres" "${store}_POSTGRES_DSN=$TABLE_V2_POSTGRES_DSN"
done
python scripts/postgres_migrate.py && (
  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 &
  api_pid=$!
  trap 'kill "$api_pid" 2>/dev/null || true' EXIT
  NODE_ENV=development npm run dev:developer
)
```

After the API is ready, open http://127.0.0.1:9031. This local example generates ephemeral keys on every launch. Use stable, separately managed keys when persisting data. For production, provide your own authentication and authorization via `CUSTOMER_AUTH_MODULE`. The [example host](server.mjs) requires this module in production mode. Set `CUSTOMER_AGENT_MODULE` to replace the [sample agent](customer-agent.mjs).

The optional `npm run test:developer-e2e` uses Docker, a temporary PostgreSQL 17 instance and a Chrome installation (`CHROME_PATH`).
