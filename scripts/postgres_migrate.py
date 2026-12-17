from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.postgres_migrations import check_postgres_migrations, run_postgres_migrations
from app.runtime_config import assert_runtime_config


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Apply or verify versioned AITable PostgreSQL schema migrations."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check that the database is at the latest known version without changing it.",
    )
    args = parser.parse_args()

    assert_runtime_config()
    result = check_postgres_migrations() if args.check else run_postgres_migrations()
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("upToDate") else 1


if __name__ == "__main__":
    raise SystemExit(main())
