"""Standalone CLI runner for the daily founder follow-up email batch (Render Cron Job compatible)."""
from __future__ import annotations

import argparse
import json
import sys

from app.db.session import SessionLocal
from app.services.founder_email import run_founder_email_batch


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Matsya daily founder follow-up email batch.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report eligible user count and quota without sending any emails.",
    )
    args = parser.parse_args(argv)

    db = SessionLocal()
    try:
        result = run_founder_email_batch(db, dry_run=args.dry_run)
        print(json.dumps(result.to_dict(), indent=2))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
