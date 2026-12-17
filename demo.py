"""Apply one proposed edit locally and inspect the original and new versions."""
import json
from pathlib import Path

from app.table_engine_v2 import TableDocument, TableEngineV2, Transaction


def main():
    fixture = Path(__file__).parent / "tests/fixtures/ops_cases/sample_table.json"
    original = TableDocument.from_dict(json.loads(fixture.read_text(encoding="utf-8")))
    proposal = Transaction.from_dict({
        "id": "demo_income",
        "base_version": original.version,
        "ops": [{
            "op": "update_cell",
            "target": {"by": "id", "value": "row_001"},
            "column_key": "income",
            "value": 12000,
        }],
        "meta": {"source": "human", "user_id": "demo", "request_id": "demo_1",
                 "timestamp": 1710000000},
    })
    result = TableEngineV2().apply_transaction(original, proposal)
    if not result.ok:
        raise RuntimeError(result)
    for document in (original, result.document):
        income = document.get_row_by_id("row_001").cells["income"]
        print(f"v{document.version} | row_001.income = {income}")


if __name__ == "__main__":
    main()
