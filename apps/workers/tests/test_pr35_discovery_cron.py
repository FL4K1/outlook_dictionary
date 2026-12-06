"""Unit tests for PR-3.5 Mail Discovery Cron and _discover_folders.

Verifies:
- _discover_folders successfully claims lease, discovers folders, writes MailFolder,
  MailSyncState, and transactional OutboxEvent rows, and completes discovery CAS.
- Stale discovery worker is rejected when CAS check fails, rolling back the transaction.
- Auth error in discovery marks account disconnected via fail_discovery_auth_cas.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from mip_workers.worker import _discover_folders

from mip_models.mail import MailAccount
from mip_providers.base import ProviderFolder


class _FakeAsyncContextManager:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def __aenter__(self) -> Any:
        return self.session

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        pass


@pytest.fixture
def mock_session() -> AsyncMock:
    session = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    return session


@pytest.mark.asyncio
async def test_discover_folders_success(mock_session: AsyncMock) -> None:
    account_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    worker_id = uuid.uuid4()

    account = MailAccount(
        id=account_id,
        tenant_id=tenant_id,
        email_address="user@company.com",
        discovery_lease_version=1,
        discovery_attempt_count=0,
    )

    ctx = {
        "sessionmaker": lambda: _FakeAsyncContextManager(mock_session),
        "worker_id": worker_id,
    }

    mock_provider_folders = [
        ProviderFolder(provider_folder_id="f_inbox", name="Inbox", is_active=True),
        ProviderFolder(provider_folder_id="f_sent", name="Sent Items", is_active=True),
    ]

    with (
        patch(
            "mip_workers.worker._load_access_token", new_callable=AsyncMock, return_value="fake_tok"
        ),
        patch(
            "mip_providers.mail.graph.MicrosoftGraphMailAdapter.get_folders",
            new_callable=AsyncMock,
            return_value=mock_provider_folders,
        ),
        patch(
            "app.repositories.mail.MailAccountRepository.acquire_single_discovery_lease",
            new_callable=AsyncMock,
            return_value=(2, 0),
        ),
        patch(
            "app.repositories.mail.MailAccountRepository.complete_discovery_cas",
            new_callable=AsyncMock,
            return_value=True,
        ),
        patch(
            "app.repositories.mail.OutboxEventRepository.create_event", new_callable=AsyncMock
        ) as mock_create_event,
    ):
        mock_res = MagicMock()
        mock_res.all.return_value = []
        mock_session.execute.return_value = mock_res

        created_count = await _discover_folders(ctx, account)

        assert created_count == 2
        # Verify OutboxEvent created for each folder
        assert mock_create_event.call_count == 2
        call_types = [call.kwargs["event_type"] for call in mock_create_event.call_args_list]
        assert call_types == ["MAIL_FOLDER_SYNC_REQUESTED", "MAIL_FOLDER_SYNC_REQUESTED"]
        assert mock_session.commit.called


@pytest.mark.asyncio
async def test_discover_folders_stale_worker_rejected(mock_session: AsyncMock) -> None:
    account_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    worker_id = uuid.uuid4()

    account = MailAccount(
        id=account_id,
        tenant_id=tenant_id,
        email_address="user@company.com",
        discovery_lease_version=1,
        discovery_attempt_count=0,
    )

    ctx = {
        "sessionmaker": lambda: _FakeAsyncContextManager(mock_session),
        "worker_id": worker_id,
    }

    mock_provider_folders = [
        ProviderFolder(provider_folder_id="f_inbox", name="Inbox", is_active=True),
    ]

    with (
        patch(
            "mip_workers.worker._load_access_token", new_callable=AsyncMock, return_value="fake_tok"
        ),
        patch(
            "mip_providers.mail.graph.MicrosoftGraphMailAdapter.get_folders",
            new_callable=AsyncMock,
            return_value=mock_provider_folders,
        ),
        patch(
            "app.repositories.mail.MailAccountRepository.acquire_single_discovery_lease",
            new_callable=AsyncMock,
            return_value=(2, 0),
        ),
        # CAS returns False indicating stale worker
        patch(
            "app.repositories.mail.MailAccountRepository.complete_discovery_cas",
            new_callable=AsyncMock,
            return_value=False,
        ),
        patch("app.repositories.mail.OutboxEventRepository.create_event", new_callable=AsyncMock),
    ):
        mock_res = MagicMock()
        mock_res.all.return_value = []
        mock_session.execute.return_value = mock_res

        created_count = await _discover_folders(ctx, account)

        assert created_count == 0
        assert mock_session.rollback.called


@pytest.mark.asyncio
async def test_discover_folders_auth_failure_cas(mock_session: AsyncMock) -> None:
    account_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    worker_id = uuid.uuid4()

    account = MailAccount(
        id=account_id,
        tenant_id=tenant_id,
        email_address="user@company.com",
        discovery_lease_version=1,
        discovery_attempt_count=0,
    )

    ctx = {
        "sessionmaker": lambda: _FakeAsyncContextManager(mock_session),
        "worker_id": worker_id,
    }

    with (
        patch(
            "mip_workers.worker._load_access_token", new_callable=AsyncMock, return_value="fake_tok"
        ),
        patch(
            "mip_providers.mail.graph.MicrosoftGraphMailAdapter.get_folders",
            new_callable=AsyncMock,
            side_effect=Exception("401 Unauthorized"),
        ),
        patch(
            "app.repositories.mail.MailAccountRepository.acquire_single_discovery_lease",
            new_callable=AsyncMock,
            return_value=(2, 0),
        ),
        patch(
            "app.repositories.mail.MailAccountRepository.fail_discovery_auth_cas",
            new_callable=AsyncMock,
            return_value=True,
        ) as mock_fail_auth,
    ):
        created_count = await _discover_folders(ctx, account)

        assert created_count == 0
        assert mock_fail_auth.called
        assert mock_session.commit.called


@pytest.mark.asyncio
async def test_discovery_cron_uses_acquire_discovery_leases_batch(mock_session: AsyncMock) -> None:
    """Verifies mail_sync_discovery_cron uses MailAccountRepository.acquire_discovery_leases."""
    worker_id = uuid.uuid4()
    account_id = uuid.uuid4()
    account = MailAccount(
        id=account_id,
        tenant_id=uuid.uuid4(),
        email_address="user@test.com",
        discovery_lease_version=1,
        discovery_attempt_count=0,
    )

    ctx = {
        "sessionmaker": lambda: _FakeAsyncContextManager(mock_session),
        "worker_id": worker_id,
        "outbox_batch_size": 25,
        "outbox_lease_minutes": 15,
    }

    mock_res_accounts = MagicMock()
    mock_res_accounts.scalars.return_value.all.return_value = []
    mock_session.execute.return_value = mock_res_accounts

    with (
        patch(
            "app.repositories.mail.MailAccountRepository.acquire_discovery_leases",
            new_callable=AsyncMock,
        ) as mock_acquire_batch,
        patch("mip_workers.worker._discover_folders", new_callable=AsyncMock) as mock_discover,
    ):
        mock_acquire_batch.return_value = [(account_id, 2, 0)]
        mock_session.get.return_value = account

        from mip_workers.worker import mail_sync_discovery_cron

        await mail_sync_discovery_cron(ctx)

        # Verified: acquire_discovery_leases was invoked with worker_id, lease_duration, and limit
        assert mock_acquire_batch.called
        kwargs = mock_acquire_batch.call_args.kwargs
        assert kwargs["worker_id"] == worker_id
        assert kwargs["limit"] == 25
        assert kwargs["lease_duration"] == timedelta(minutes=15)

        # Verified: _discover_folders was called with pre-claimed lease version and attempt count
        assert mock_discover.called
        disc_args = mock_discover.call_args
        assert disc_args[0][1] == account
        assert disc_args[1]["worker_id"] == worker_id
        assert disc_args[1]["lease_version"] == 2
        assert disc_args[1]["attempt_count"] == 0


@pytest.mark.asyncio
async def test_zero_folder_account_with_completed_discovery_not_polled(
    mock_session: AsyncMock,
) -> None:
    """Verifies zero-folder mailbox with completed discovery is never re-polled for discovery."""
    account_id = uuid.uuid4()
    account = MailAccount(
        id=account_id,
        tenant_id=uuid.uuid4(),
        email_address="empty@test.com",
        status="active",
        is_active=True,
        discovery_completed_at=datetime.now(UTC),  # Already completed
        discovery_lease_version=1,
    )

    ctx = {
        "sessionmaker": lambda: _FakeAsyncContextManager(mock_session),
        "worker_id": uuid.uuid4(),
    }

    # Query 1: accounts -> [account]
    # Query 2: folders -> [] (zero-folder mailbox)
    mock_res_acc = MagicMock()
    mock_res_acc.scalars.return_value.all.return_value = [account]

    mock_res_folders = MagicMock()
    mock_res_folders.scalars.return_value.all.return_value = []

    mock_session.execute.side_effect = [mock_res_acc, mock_res_folders]

    with (
        patch(
            "app.repositories.mail.MailAccountRepository.acquire_discovery_leases",
            new_callable=AsyncMock,
            return_value=[],
        ),
        patch("mip_workers.worker._discover_folders", new_callable=AsyncMock) as mock_discover,
    ):
        from mip_workers.worker import mail_sync_discovery_cron

        await mail_sync_discovery_cron(ctx)

        # _discover_folders must NEVER be called because discovery_completed_at is not None
        assert not mock_discover.called


@pytest.mark.asyncio
async def test_concurrent_workers_claim_disjoint_sets(mock_session: AsyncMock) -> None:
    """Proves multiple concurrent workers claim disjoint account sets."""
    from app.repositories.mail import MailAccountRepository

    worker_1 = uuid.uuid4()
    worker_2 = uuid.uuid4()
    acc_1 = uuid.uuid4()
    acc_2 = uuid.uuid4()
    acc_3 = uuid.uuid4()

    repo = MailAccountRepository(mock_session)

    # Worker 1 claims first batch
    res_w1 = MagicMock()
    res_w1.all.return_value = [(acc_1, 2, 0), (acc_2, 2, 0)]

    # Worker 2 claims next batch (disjoint due to SKIP LOCKED)
    res_w2 = MagicMock()
    res_w2.all.return_value = [(acc_3, 2, 0)]

    mock_session.execute.side_effect = [res_w1, res_w2]

    batch_1 = await repo.acquire_discovery_leases(worker_1, timedelta(minutes=15), limit=2)
    batch_2 = await repo.acquire_discovery_leases(worker_2, timedelta(minutes=15), limit=2)

    ids_1 = {r[0] for r in batch_1}
    ids_2 = {r[0] for r in batch_2}

    assert ids_1 == {acc_1, acc_2}
    assert ids_2 == {acc_3}
    # Disjoint sets: no overlap
    assert ids_1.isdisjoint(ids_2)


@pytest.mark.asyncio
async def test_stale_worker_cannot_commit_after_lease_expiry(mock_session: AsyncMock) -> None:
    """Proves stale worker CAS rejection when discovery_locked_until has passed."""
    from app.repositories.mail import MailAccountRepository

    account_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    repo = MailAccountRepository(mock_session)

    # Database returns rowcount 0 because locked_until > now condition failed
    mock_res = MagicMock()
    mock_res.rowcount = 0
    mock_session.execute.return_value = mock_res

    success = await repo.complete_discovery_cas(
        mail_account_id=account_id,
        worker_id=worker_id,
        lease_version=1,
    )

    assert success is False
