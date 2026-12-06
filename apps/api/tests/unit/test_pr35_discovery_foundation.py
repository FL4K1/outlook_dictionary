"""PR-3.5 Discovery Foundation & Lifecycle Service Test Suite.

Verifies:
- Atomic discovery leasing and CAS operations in MailAccountRepository.
- Stale worker rejection and version fencing.
- Exponential backoff calculation and error handling.
- MailLifecycleService reauthorization lease invalidation and state restoration.
- MailLifecycleService transactional OutboxEvent folder sync enqueueing.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.mail.service import MailLifecycleService
from app.repositories.mail import MailAccountRepository
from mip_models.mail import MailAccount, MailFolder


@pytest.fixture
def mock_session() -> AsyncMock:
    session = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    return session


@pytest.mark.asyncio
async def test_acquire_single_discovery_lease_success(mock_session: AsyncMock) -> None:
    account_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    repo = MailAccountRepository(mock_session)

    mock_result = MagicMock()
    mock_result.first.return_value = (2, 0)
    mock_session.execute.return_value = mock_result

    lease = await repo.acquire_single_discovery_lease(
        mail_account_id=account_id,
        worker_id=worker_id,
        lease_duration=timedelta(minutes=15),
    )

    assert lease == (2, 0)
    assert mock_session.execute.called
    assert mock_session.flush.called


@pytest.mark.asyncio
async def test_acquire_single_discovery_lease_already_locked(mock_session: AsyncMock) -> None:
    account_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    repo = MailAccountRepository(mock_session)

    mock_result = MagicMock()
    mock_result.first.return_value = None
    mock_session.execute.return_value = mock_result

    lease = await repo.acquire_single_discovery_lease(
        mail_account_id=account_id,
        worker_id=worker_id,
        lease_duration=timedelta(minutes=15),
    )

    assert lease is None


@pytest.mark.asyncio
async def test_complete_discovery_cas_success(mock_session: AsyncMock) -> None:
    account_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    repo = MailAccountRepository(mock_session)

    mock_result = MagicMock()
    mock_result.rowcount = 1
    mock_session.execute.return_value = mock_result

    success = await repo.complete_discovery_cas(
        mail_account_id=account_id,
        worker_id=worker_id,
        lease_version=3,
    )

    assert success is True


@pytest.mark.asyncio
async def test_complete_discovery_cas_stale_worker_rejected(mock_session: AsyncMock) -> None:
    account_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    repo = MailAccountRepository(mock_session)

    # rowcount 0 indicates stale worker lease_version mismatch
    mock_result = MagicMock()
    mock_result.rowcount = 0
    mock_session.execute.return_value = mock_result

    success = await repo.complete_discovery_cas(
        mail_account_id=account_id,
        worker_id=worker_id,
        lease_version=2,
    )

    assert success is False


@pytest.mark.asyncio
async def test_fail_discovery_recoverable_cas_backoff(mock_session: AsyncMock) -> None:
    account_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    repo = MailAccountRepository(mock_session)

    mock_result = MagicMock()
    mock_result.rowcount = 1
    mock_session.execute.return_value = mock_result

    success = await repo.fail_discovery_recoverable_cas(
        mail_account_id=account_id,
        worker_id=worker_id,
        lease_version=1,
        attempt_count=2,
        error_msg="Graph throttled 429",
    )

    assert success is True
    assert mock_session.execute.called


@pytest.mark.asyncio
async def test_fail_discovery_auth_cas_disconnects(mock_session: AsyncMock) -> None:
    account_id = uuid.uuid4()
    worker_id = uuid.uuid4()
    repo = MailAccountRepository(mock_session)

    mock_result = MagicMock()
    mock_result.rowcount = 1
    mock_session.execute.return_value = mock_result

    success = await repo.fail_discovery_auth_cas(
        mail_account_id=account_id,
        worker_id=worker_id,
        lease_version=1,
        error_msg="Token expired 401",
    )

    assert success is True
    assert mock_session.execute.called


@pytest.mark.asyncio
async def test_mail_lifecycle_reauthorization_invalidates_discovery_lease(
    mock_session: AsyncMock,
) -> None:
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    account_id = uuid.uuid4()
    existing_account = MailAccount(
        id=account_id,
        tenant_id=tenant_id,
        email_address="user@company.com",
        display_name="User",
        status="disconnected",
        is_active=False,
        sync_error="Token expired",
        discovery_locked_by=uuid.uuid4(),
        discovery_locked_until=datetime.now(UTC) + timedelta(minutes=10),
        discovery_lease_version=5,
    )

    mock_identity = MagicMock()
    mock_identity.provider_email = "user@company.com"
    mock_idp_cred = MagicMock()
    mock_idp_cred.encrypted_access_token = b"enc_acc"
    mock_idp_cred.encrypted_refresh_token = b"enc_ref"
    mock_idp_cred.token_expires_at = datetime.now(UTC) + timedelta(hours=1)
    mock_idp_cred.scopes = ["Mail.Read"]
    mock_idp_cred.encryption_key_id = "k1"

    # Query 1: (Identity, IdentityProviderCredential)
    # Query 2: existing_acc
    # Query 3: prov_cred
    res1 = MagicMock()
    res1.first.return_value = (mock_identity, mock_idp_cred)

    res2 = MagicMock()
    res2.scalars.return_value.first.return_value = existing_account

    res3 = MagicMock()
    res3.scalars.return_value.first.return_value = None

    mock_session.execute.side_effect = [res1, res2, res3]

    from app.auth.context import AuthenticationContext

    context = AuthenticationContext(
        request_id="req-1",
        correlation_id="corr-1",
        user_id=user_id,
        tenant_id=tenant_id,
        session_id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        role_names=frozenset({"admin"}),
        permissions=frozenset({"mail:manage"}),
    )

    service = MailLifecycleService(mock_session, settings=MagicMock(), encryption=MagicMock())
    result = await service.connect_account(context)

    assert result.id == account_id
    assert result.status == "active"
    assert result.is_active is True
    assert result.sync_error is None
    # Reauth must clear discovery lock and bump lease version
    assert result.discovery_locked_by is None
    assert result.discovery_locked_until is None
    assert result.discovery_lease_version == 6
    assert result.next_discovery_attempt_at is not None
    assert mock_session.commit.called


@pytest.mark.asyncio
async def test_mail_lifecycle_enqueue_folder_sync_transactional_outbox(
    mock_session: AsyncMock,
) -> None:
    tenant_id = uuid.uuid4()
    folder_id = uuid.uuid4()
    account_id = uuid.uuid4()
    user_id = uuid.uuid4()

    folder = MailFolder(
        id=folder_id,
        tenant_id=tenant_id,
        mail_account_id=account_id,
        provider_folder_id="f1",
        name="Inbox",
        is_active=True,
    )

    from app.auth.context import AuthenticationContext

    context = AuthenticationContext(
        request_id="req-2",
        correlation_id="corr-2",
        user_id=user_id,
        tenant_id=tenant_id,
        session_id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        role_names=frozenset({"admin"}),
        permissions=frozenset({"mail:manage"}),
    )

    # Query 1: select(MailFolder)
    res_folders = MagicMock()
    res_folders.scalars.return_value.all.return_value = [folder]

    # Query 2: select(OutboxEvent) pending check -> None
    res_existing_event = MagicMock()
    res_existing_event.scalars.return_value.first.return_value = None

    mock_session.execute.side_effect = [res_folders, res_existing_event]

    service = MailLifecycleService(mock_session, settings=MagicMock(), encryption=MagicMock())
    enqueued = await service.enqueue_folder_sync(context, account_id)

    assert enqueued == 1
    assert mock_session.add.called
    assert mock_session.flush.called
    assert mock_session.commit.called
