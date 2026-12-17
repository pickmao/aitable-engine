# AITable Engine

[简体中文](README.zh-CN.md)

A Python table engine for applications that accept edits from people or AI agents. Submit a transaction against a known table version, inspect the resulting document and keep a history of accepted changes.

## Try a local edit

From the repository root, run the example with Python 3.13. No server, model key or third-party package is needed.

```sh
python demo.py
```

The [example](demo.py) changes a single income cell in a sample budget. It prints both snapshots without writing to a database.

```text
v1 | row_001.income = 10000
v2 | row_001.income = 12000
```

## Integration

1. Load a [table document](tests/fixtures/ops_cases/sample_table.json) with `TableDocument.from_dict`.
2. Convert an edit into a `Transaction` with a base version and explicit operations. Check permissions in your application before accepting an edit.
3. Call `TableEngineV2.apply_transaction` and check `result.ok`. Review the proposed document before saving. Use a [store](app/table_engine_v2/store.py) for versioned writes and undo.

The [transaction engine](app/table_engine_v2), [schema and validation](app/table_engine) and [formula evaluator](app/expr) are included. Storage options include memory, SQLite and PostgreSQL. Supply your own UI, authentication, model integration and approval workflow.

## Tests

```sh
python -m pip install pytest
python -m pytest -q
```

For optional PostgreSQL tests, install `psycopg2-binary` and set `TABLE_V2_TEST_POSTGRES_DSN` to a disposable test database. Never point tests at production data.

## License

AITable Engine is distributed under the [GNU Affero General Public License, version 3 only](LICENSE) (AGPL-3.0-only).
