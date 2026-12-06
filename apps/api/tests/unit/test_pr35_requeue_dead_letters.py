"""Unit tests for scripts/requeue_dead_letters.py."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from scripts.requeue_dead_letters import requeue_dead_letters


class _FakeAsyncContextManager:
    def __init__(self, session: AsyncMock) -> None:
        self.session = session

    async def __aenter__(self) -> AsyncMock:
        return self.session

    async def __aexit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        pass


@pytest.mark.asyncio
async def test_requeue_dead_letters_dry_run() -> None:
    event_id1 = uuid.uuid4()
    event_id2 = uuid.uuid4()

    mock_session = AsyncMock()
    mock_session.commit = AsyncMock()

    # First call: count_res scalar
    count_res = MagicMock()
    count_res.scalar.return_value = 5

    # Second call: candidate rows
    candidates_res = [(event_id1, 3), (event_id2, 4)]

    mock_session.execute.side_effect = [count_res, candidates_res]

    mock_engine = AsyncMock()
    mock_engine.dispose = AsyncMock()

    session_factory = lambda: _FakeAsyncContextManager(mock_session)  # noqa: E731

    with (
        patch("scripts.requeue_dead_letters.create_async_engine", return_value=mock_engine),
        patch("scripts.requeue_dead_letters.async_sessionmaker", return_value=session_factory),
    ):
        results = await requeue_dead_letters(
            limit=10, dry_run=True, database_url="sqlite+aiosqlite:///:memory:"
        )

        assert len(results) == 2
        assert results[0] == {"id": str(event_id1), "original_attempts": 3}
        assert results[1] == {"id": str(event_id2), "original_attempts": 4}
        # In dry run, commit should NOT be called
        assert not mock_session.commit.called


@pytest.mark.asyncio
async def test_requeue_dead_letters_normal_execution() -> None:
    event_id = uuid.uuid4()

    mock_session = AsyncMock()
    mock_session.commit = AsyncMock()

    # First call: count_res scalar
    count_res = MagicMock()
    count_res.scalar.return_value = 1

    # Second call: update CTE returning rows
    updated_rows = [(event_id, 5)]

    mock_session.execute.side_effect = [count_res, updated_rows]

    mock_engine = AsyncMock()
    mock_engine.dispose = AsyncMock()

    session_factory = lambda: _FakeAsyncContextManager(mock_session)  # noqa: E731

    with (
        patch("scripts.requeue_dead_letters.create_async_engine", return_value=mock_engine),
        patch("scripts.requeue_dead_letters.async_sessionmaker", return_value=session_factory),
    ):
        results = await requeue_dead_letters(
            limit=10, dry_run=False, database_url="sqlite+aiosqlite:///:memory:"
        )

        assert len(results) == 1
        assert results[0] == {"id": str(event_id), "original_attempts": 5}
        # In normal run, commit MUST be called
        assert mock_session.commit.called
