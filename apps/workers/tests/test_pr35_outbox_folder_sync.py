"""Unit tests for PR-3.5 OutboxWorker folder sync event dispatching.

Verifies:
- MAIL_FOLDER_SYNC_REQUESTED events are picked up and dispatched to ARQ with deterministic job IDs.
- ARQ dispatch failures trigger _fail_recoverable with exponential backoff.
- Successful ARQ dispatch marks event DONE via CAS fencing.
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

import pytest
from mip_workers.outbox_worker import OutboxWorker

from mip_models.mail import OutboxEvent, OutboxEventStatus


@pytest.fixture
def mock_session() -> AsyncMock:
    session = AsyncMock()
    session.in_transaction.return_value = False
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    return session


@pytest.mark.asyncio
async def test_process_folder_sync_requested_success(mock_session: AsyncMock) -> None:
    event_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    folder_id = uuid.uuid4()
    tenant_id = uuid.uuid4()

    event = OutboxEvent(
        id=event_id,
        tenant_id=tenant_id,
        aggregate_id=folder_id,
        aggregate_version=1,
        event_type="MAIL_FOLDER_SYNC_REQUESTED",
        status=OutboxEventStatus.PENDING,
        payload={"mail_folder_id": str(folder_id), "tenant_id": str(tenant_id)},
        lease_version=1,
    )

    mock_arq = AsyncMock()
    mock_arq.enqueue_job = AsyncMock()

    worker = OutboxWorker(session=mock_session, arq_redis=mock_arq)
    worker.outbox_repo.acquire_outbox_lease = AsyncMock(return_value=2)
    worker.outbox_repo.get = AsyncMock(return_value=event)
    worker.outbox_repo.update_status_cas = AsyncMock(return_value=True)

    result = await worker.process_outbox_event(event_id, worker_id)

    assert result is True
    mock_arq.enqueue_job.assert_called_once_with(
        "sync_mailbox_job",
        str(folder_id),
        _job_id=f"sync:{folder_id}:{event_id}",
    )
    worker.outbox_repo.update_status_cas.assert_called_once_with(
        event_id,
        worker_id,
        2,
        new_status=OutboxEventStatus.DONE,
    )
    assert mock_session.commit.called


@pytest.mark.asyncio
async def test_process_folder_sync_requested_arq_failure(mock_session: AsyncMock) -> None:
    event_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    folder_id = uuid.uuid4()
    tenant_id = uuid.uuid4()

    event = OutboxEvent(
        id=event_id,
        tenant_id=tenant_id,
        aggregate_id=folder_id,
        aggregate_version=1,
        event_type="MAIL_FOLDER_SYNC_REQUESTED",
        status=OutboxEventStatus.PENDING,
        payload={"mail_folder_id": str(folder_id), "tenant_id": str(tenant_id)},
        lease_version=1,
    )

    mock_arq = AsyncMock()
    mock_arq.enqueue_job.side_effect = Exception("Redis connection refused")

    worker = OutboxWorker(session=mock_session, arq_redis=mock_arq)
    worker.outbox_repo.acquire_outbox_lease = AsyncMock(return_value=2)
    worker.outbox_repo.get = AsyncMock(return_value=event)
    worker.outbox_repo.update_status_cas = AsyncMock(return_value=True)

    result = await worker.process_outbox_event(event_id, worker_id)

    assert result is False
    worker.outbox_repo.update_status_cas.assert_called_once()
    call_kwargs = worker.outbox_repo.update_status_cas.call_args[1]
    assert call_kwargs["new_status"] == OutboxEventStatus.PENDING
    assert "Redis connection refused" in call_kwargs["last_error"]
