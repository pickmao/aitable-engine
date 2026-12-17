# AITable Community

[简体中文](README.zh-CN.md) · [React SDK](packages/react/README.md) · [Embedding example](examples/react-self-hosted/README.md)

Run a spreadsheet workbench locally, or embed the React grid in your own product. AITable combines a FastAPI service, a versioned Python table engine and an optional tool-calling AI assistant. Review proposed changes before committing them, inspect history and undo edits.

## Start with Docker Compose

```sh
git clone https://github.com/pickmao/aitable-engine.git
cd aitable-engine
docker compose up -d --build --wait
```

Open [the workbench](http://127.0.0.1:8080/login?mode=register), create a local account, then open your first table. Try editing a cell, exporting Excel, or inviting another registered account to a workspace. Shared editing uses a single writer lease. The app also supports collection forms. Localhost links only work on this machine.

- **Trusted local use only.** Local registration accepts unverified email addresses as identifiers. Anyone with access to this port can register. Use test addresses, avoid sensitive data and keep the loopback binding. Email verification, password recovery by email, hosted billing and subscriptions are outside this local setup.
- SQLite files and signing keys live in the named volume `community-data`. Stop with `docker compose down`. Keep the volume and back it up while stopped. Deleting the volume removes accounts, keys and tables.
- Check `docker compose logs aitable` and [readiness](http://127.0.0.1:8080/api/health/ready). Set `AITABLE_PORT=18080` in a root `.env` if 8080 is occupied, then use that port in the URL.

## Optional AI assistant

By default model calls are off. To enable them, put these settings in a private root `.env`, replacing the example values. Run `docker compose up -d --wait` again.

```dotenv
TABLE_AGENT_ENABLED=true
QWEN_BASE_URL=https://provider.example/v1
QWEN_MODEL=your-tool-calling-model
QWEN_API_KEY=your-server-side-key
```

The adapter expects an OpenAI-compatible chat completions endpoint with tool calls and streaming. The endpoint must be reachable from the container. The instance shares one provider key among registered users. Prompts, table context and tool results can reach that provider and incur charges. Guest AI is disabled. Keep the key out of frontend variables and Git.

## Run from source

Use Python 3.12 in a fresh virtual environment and Node.js 22.22+. From the repository root:

```sh
python -m pip install -r requirements-community.txt
npm --prefix frontend ci
npm --prefix frontend run build
python community.py
```

The native launcher uses `./data` and port 8080. Set model variables in the process environment for this launcher. Use a separate data directory for testing. The original dependency-free engine example still works with `python demo.py`.

## Integrate

- [Frontend](frontend/src) · [FastAPI routes](app/api/routers) · [transaction engine](app/table_engine_v2) · [expression evaluator](app/expr)
- [React](packages/react), [HTTP client](packages/client) and [Agent tools](packages/agent-tools) are local npm workspaces. Follow the [separate developer-mode example](examples/react-self-hosted/README.md) for delegated authentication and PostgreSQL.
- For native MCP, use the same data directory as the native app. In another shell set `AITABLE_MCP_ACTOR_USER_ID` to your own `data.user.userId` from the authenticated `GET /api/auth/me` response. Run `python community.py mcp`. Connect a trusted local client to `http://127.0.0.1:8010/mcp`. This separate service acts as the selected user without per-client authentication. Never expose it publicly.

## Verify

```sh
python -m pip install pytest
python -m pytest -q
python -m tests.smoke_model
npm ci
npm run test:packages
```

The model check uses a local stub. Optional PostgreSQL tests require a disposable `TABLE_V2_TEST_POSTGRES_DSN`. Against a disposable local instance with AI disabled, run `python tests/smoke_community.py` to create two test accounts, check access isolation and exercise Excel export and import preflight.

## License

[GNU Affero General Public License version 3 only](LICENSE) (AGPL-3.0-only). Third-party dependencies retain their own licenses.
