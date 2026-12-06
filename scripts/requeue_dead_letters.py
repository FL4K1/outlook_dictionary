#!/usr/bin/env python3
"""Safe Dead-Letter Requeue Script (PR-3.5 Phase B).

Safely requeues dead-lettered OutboxEvents using an atomic PostgreSQL CTE with
FOR UPDATE SKIP LOCKED, resetting attempt_count to 0 and bumping lease_version.

Supports --dry-run to audit eligible candidates without mutating database state.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.common.config import get_settings

logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","message":"%(message)s"}',
)
logger = logging.getLogger("requeue_dead_letters")

REQUEUE_CTE_SQL = """
WITH candidates AS (
    SELECT id, attempt_count as original_attempts
    FROM outbox_events
    WHERE status = 'DEAD_LETTER' AND (locked_by IS NULL OR locked_until < NOW())
    ORDER BY created_at ASC
    LIMIT :limit
    FOR UPDATE SKIP LOCKED
)
UPDATE outbox_events o
SET status = 'PENDING',
    attempt_count = 0,
    locked_by = NULL,
    locked_until = NULL,
    lease_version = o.lease_version + 1
FROM candidates c
WHERE o.id = c.id
RETURNING c.id, c.original_attempts;
"""

DRY_RUN_CANDIDATES_SQL = """
SELECT id, attempt_count as original_attempts
FROM outbox_events
WHERE status = 'DEAD_LETTER' AND (locked_by IS NULL OR locked_until < NOW())
ORDER BY created_at ASC
LIMIT :limit;
"""

COUNT_REMAINING_SQL = """
SELECT count(*) FROM outbox_events WHERE status = 'DEAD_LETTER';
"""


async def requeue_dead_letters(
    limit: int = 100,
    dry_run: bool = False,
    database_url: str | None = None,
) -> list[dict[str, Any]]:
    """Execute dead letter requeue operation.

    Returns:
        List of dicts with 'id' and 'original_attempts' for each affected event.
    """
    settings = get_settings()
    db_url = database_url or settings.database_url

    engine = create_async_engine(db_url)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    results: list[dict[str, Any]] = []

    try:
        async with session_factory() as session:
            # Check remaining dead letter heuristic before processing
            count_res = await session.execute(text(COUNT_REMAINING_SQL))
            total_dead_letters_before = count_res.scalar() or 0

            if dry_run:
                logger.info(
                    "Executing in DRY-RUN mode (no database state mutations will be committed)"
                )
                stmt = text(DRY_RUN_CANDIDATES_SQL).bindparams(limit=limit)
                rows = await session.execute(stmt)
                for row in rows:
                    results.append({"id": str(row[0]), "original_attempts": row[1]})
                logger.info(
                    "DRY-RUN found %d eligible candidate(s) out of %d dead letters",
                    len(results),
                    total_dead_letters_before,
                )
            else:
                stmt = text(REQUEUE_CTE_SQL).bindparams(limit=limit)
                rows = await session.execute(stmt)
                for row in rows:
                    results.append({"id": str(row[0]), "original_attempts": row[1]})
                await session.commit()
                logger.info(
                    "Successfully requeued %d dead-letter event(s) out of %d initially pending",
                    len(results),
                    total_dead_letters_before,
                )

        # Output audit trail structured log
        audit_payload = {
            "mode": "dry_run" if dry_run else "requeued",
            "batch_count": len(results),
            "events": results,
        }
        print(json.dumps(audit_payload, indent=2))  # noqa: T201

    finally:
        await engine.dispose()

    return results


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Safely requeue DEAD_LETTER outbox events back to PENDING."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum number of dead letter events to process in one batch (default: 100)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Query and display eligible candidates without mutating database state",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    asyncio.run(requeue_dead_letters(limit=args.limit, dry_run=args.dry_run))


if __name__ == "__main__":
    main()
