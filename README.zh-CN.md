# AITable Engine

[English](README.md)

一个用 Python 编写的表格引擎，适合需要处理人工编辑或 AI 修改建议的应用。每次修改都指定表格的基础版本。应用可以先比较修改前后的数据，再决定是否保存。

## 在本地试一次修改

在仓库根目录用 Python 3.13 运行以下命令。示例无需服务器、模型密钥或第三方依赖。

```sh
python demo.py
```

[示例](demo.py)把月度收支表中第一行的收入从 10000 改为 12000，输出两个版本的值，不写入数据库。

```text
v1 | row_001.income = 10000
v2 | row_001.income = 12000
```

## 接入流程

1. 用 `TableDocument.from_dict` 载入[表格文档](tests/fixtures/ops_cases/sample_table.json)。
2. 把修改整理为包含基础版本和具体操作的 `Transaction`。由你的应用检查用户或 AI 的操作权限。
3. 调用 `TableEngineV2.apply_transaction`，检查 `result.ok`，确认结果后再保存。需要版本管理和撤销时，使用[存储接口](app/table_engine_v2/store.py)。

本仓库包含[事务引擎](app/table_engine_v2)、[表格结构与校验](app/table_engine)和[公式计算](app/expr)，支持内存、SQLite 和 PostgreSQL 存储。界面、身份验证、模型调用和审批流程由接入方提供。

## 运行测试

```sh
python -m pip install pytest
python -m pytest -q
```

运行可选的 PostgreSQL 测试时，安装 `psycopg2-binary`，并将 `TABLE_V2_TEST_POSTGRES_DSN` 指向可丢弃的测试数据库。请勿使用生产数据库。

## 许可证

AITable Engine 采用 [GNU Affero 通用公共许可证第 3 版](LICENSE)（AGPL-3.0-only）。
