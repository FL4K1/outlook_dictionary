"""Seed database with development tenant, user, mail account, and session."""

import asyncio
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.sessions import SessionService
from app.auth.tokens import TokenService
from app.common.config import get_settings
from app.repositories.auth import DeviceSessionRepository, RefreshTokenFamilyRepository
from app.repositories.core import RoleRepository
from mip_models.base import SystemRole
from mip_models.database import AsyncSessionFactory, get_async_engine
from mip_models.mail import MailAccount, MailFolder
from mip_models.organization import Organization
from mip_models.tenant import Tenant
from mip_models.user import Membership, User


async def seed_data(session: AsyncSession) -> tuple[str, str]:
    # 1. Organization
    org_res = await session.execute(select(Organization).limit(1))
    org = org_res.scalars().first()
    if not org:
        org = Organization(name="Acme Corporation", slug="acme-corp")
        session.add(org)
        await session.flush()

    # 2. Tenant
    tenant_res = await session.execute(select(Tenant).where(Tenant.organization_id == org.id))
    tenant = tenant_res.scalars().first()
    if not tenant:
        tenant = Tenant(
            name="Acme Production", slug="acme-prod", organization_id=org.id, is_active=True
        )
        session.add(tenant)
        await session.flush()

    # 3. User
    user_res = await session.execute(select(User).where(User.email == "demo@example.com"))
    user = user_res.scalars().first()
    if not user:
        user = User(
            email="demo@example.com",
            display_name="Demo User",
            is_active=True,
            is_platform_admin=True,
        )
        session.add(user)
        await session.flush()

    # 4. Role & Membership
    role_repo = RoleRepository(session)
    member_role = await role_repo.get_system_role(SystemRole.PLATFORM_ADMIN)
    if not member_role:
        member_role = await role_repo.get_system_role(SystemRole.MEMBER)

    mem_res = await session.execute(
        select(Membership).where(Membership.user_id == user.id, Membership.tenant_id == tenant.id)
    )
    if not mem_res.scalars().first() and member_role:
        mem = Membership(
            user_id=user.id,
            tenant_id=tenant.id,
            role_id=member_role.id,
            is_active=True,
        )
        session.add(mem)
        await session.flush()

    # 5. Connected Mail Account
    mail_res = await session.execute(
        select(MailAccount).where(
            MailAccount.tenant_id == tenant.id,
            MailAccount.email_address == "alex.chen@acme-corp.com",
        )
    )
    mail_acc = mail_res.scalars().first()
    now = datetime.now(UTC)
    if not mail_acc:
        mail_acc = MailAccount(
            tenant_id=tenant.id,
            email_address="alex.chen@acme-corp.com",
            display_name="Alex Chen (Executive)",
            provider_type="microsoft_graph",
            account_type="user",
            status="active",
            is_active=True,
            connected_by=user.id,
            connected_at=now,
            last_sync_at=now,
            discovery_completed_at=now,
            discovery_attempt_count=1,
            settings={},
        )
        session.add(mail_acc)
        await session.flush()

        # Folders
        folders = [
            MailFolder(
                tenant_id=tenant.id,
                mail_account_id=mail_acc.id,
                provider_folder_id="inbox-01",
                name="Inbox",
                is_active=True,
            ),
            MailFolder(
                tenant_id=tenant.id,
                mail_account_id=mail_acc.id,
                provider_folder_id="sent-01",
                name="Sent Items",
                is_active=True,
            ),
            MailFolder(
                tenant_id=tenant.id,
                mail_account_id=mail_acc.id,
                provider_folder_id="archive-01",
                name="Archive",
                is_active=True,
            ),
        ]
        session.add_all(folders)
        await session.flush()

    # Also seed a second account that has discovery in progress
    mail_pending_res = await session.execute(
        select(MailAccount).where(
            MailAccount.tenant_id == tenant.id,
            MailAccount.email_address == "ops-team@acme-corp.com",
        )
    )
    if not mail_pending_res.scalars().first():
        mail_pending = MailAccount(
            tenant_id=tenant.id,
            email_address="ops-team@acme-corp.com",
            display_name="Operations Mailbox",
            provider_type="microsoft_graph",
            account_type="shared",
            status="active",
            is_active=True,
            connected_by=user.id,
            connected_at=now,
            last_sync_at=None,
            discovery_completed_at=None,
            discovery_attempt_count=0,
            settings={},
        )
        session.add(mail_pending)
        await session.flush()

    # 6. DeviceSession & Refresh Token
    settings = get_settings()
    token_service = TokenService(settings)
    session_service = SessionService(
        device_session_repo=DeviceSessionRepository(session),
        refresh_token_family_repo=RefreshTokenFamilyRepository(session),
        token_service=token_service,
        settings=settings,
    )
    _, token_pair = await session_service.create_session(
        user_id=user.id,
        tenant_id=tenant.id,
    )

    from app.auth.tokens import AccessTokenSubject

    access_token = token_service.create_access_token(
        AccessTokenSubject(
            user_id=user.id,
            tenant_id=tenant.id,
            organization_id=org.id,
            session_id=_.id,
        )
    )

    await session.commit()
    return token_pair.plaintext, access_token


async def main() -> None:
    settings = get_settings()
    engine = get_async_engine(settings.database_url)
    factory = AsyncSessionFactory(engine)

    session_gen = factory.get_session()
    session = await anext(session_gen)
    try:
        await seed_data(session)
        print("SEED_SUCCESS")  # noqa: T201
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
