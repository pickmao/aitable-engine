# AITable 社区版

[English](README.md) · [React 组件](packages/react/README.md) · [嵌入示例](examples/react-self-hosted/README.md)

在自己的电脑上运行表格工作台，也可以把 React 表格嵌入现有应用。社区版包含 FastAPI 后端、Python 表格引擎和可选的 AI 助手。你可以预览修改建议、确认执行、查看历史和撤销操作。

## 用 Docker Compose 启动

```sh
git clone https://github.com/pickmao/aitable-engine.git
cd aitable-engine
docker compose up -d --build --wait
```

打开[本地注册页](http://127.0.0.1:8080/login?mode=register)，创建账号后进入第一张表。可以手动编辑、导入导出 Excel、发布收集表单，或邀请另一个已注册账号加入工作区。共享表格同一时间只允许一人写入。默认本机链接仅能在这台电脑上使用。

- **仅限可信本地环境。** 邮箱仅作为登录名，不验证归属。任何能访问此端口的人都能注册，请使用测试邮箱，保留本机绑定，避免放入敏感数据。默认部署不提供邮箱验证、邮件找回密码、订阅和支付。
- SQLite 数据和签名密钥保存在 `community-data` 命名卷中。使用 `docker compose down` 停止，停机后备份数据卷。删除卷会同时删除账号、密钥和表格。
- 启动异常时查看 `docker compose logs aitable` 和[健康检查](http://127.0.0.1:8080/api/health/ready)。如果端口占用，在根目录 `.env` 写入 `AITABLE_PORT=18080`，重新启动后用新端口访问。

## 选配 AI 助手

默认关闭模型调用。需要时在仓库根目录新建私有 `.env`，填写以下配置并替换示例值，然后执行 `docker compose up -d --wait`。

```dotenv
TABLE_AGENT_ENABLED=true
QWEN_BASE_URL=https://provider.example/v1
QWEN_MODEL=your-tool-calling-model
QWEN_API_KEY=your-server-side-key
```

模型服务需要兼容 OpenAI Chat Completions，支持工具调用和流式响应，且容器可以访问该地址。注册用户共用服务端密钥。提示词、表格上下文和工具返回值可能发送给该服务，并产生费用。访客默认不能使用 AI。不要将密钥写入前端变量或提交到 Git。

## 从源码运行

建议使用 Python 3.12 独立虚拟环境和 Node.js 22.22 以上版本。在仓库根目录执行以下命令。

```sh
python -m pip install -r requirements-community.txt
npm --prefix frontend ci
npm --prefix frontend run build
python community.py
```

原生启动器默认使用 `./data` 和端口 8080。模型变量请在启动进程前设置。测试时使用独立数据目录。只想试用 Python 引擎时可直接运行 `python demo.py`，无需安装依赖。

## 开发者接入

- [工作台](frontend/src) · [API 路由](app/api/routers) · [事务引擎](app/table_engine_v2) · [公式计算](app/expr)
- [React 组件](packages/react)、[HTTP 客户端](packages/client) 和 [Agent 工具](packages/agent-tools) 通过本地 npm 工作区提供。委托认证和 PostgreSQL 的接入方式见[独立开发者模式示例](examples/react-self-hosted/README.md)。
- 原生运行 MCP 时，使用与原生工作台相同的数据目录。在另一终端将环境变量 `AITABLE_MCP_ACTOR_USER_ID` 设为已登录的 `GET /api/auth/me` 响应中的本人 `data.user.userId`，运行 `python community.py mcp`。可信本地客户端连接 `http://127.0.0.1:8010/mcp`。该独立服务以指定用户身份运行，不单独验证客户端，切勿暴露到公网。

## 验证

```sh
python -m pip install pytest
python -m pytest -q
python -m tests.smoke_model
npm ci
npm run test:packages
```

模型检查使用本地模拟服务。可选 PostgreSQL 测试需要将 `TABLE_V2_TEST_POSTGRES_DSN` 指向可丢弃的测试库。在关闭 AI 的临时本地实例上运行 `python tests/smoke_community.py` 会创建两个测试账号，并验证权限隔离、Excel 导出和导入预检。

## 许可证

采用 [GNU Affero 通用公共许可证第 3 版](LICENSE)（AGPL-3.0-only）。第三方依赖保留各自的许可证。
