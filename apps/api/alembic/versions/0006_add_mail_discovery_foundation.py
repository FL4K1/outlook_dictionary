"""Add mail discovery foundation columns and partial index.

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-10

Adds the schema extensions for PR-3.5 Mail Discovery:
- mail_accounts discovery columns:
    * discovery_completed_at
    * discovery_attempt_count
    * next_discovery_attempt_at
    * discovery_locked_by
    * discovery_locked_until
    * discovery_lease_version
- partial index idx_mail_accounts_discovery_pending
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "mail_accounts",
        sa.Column(
            "discovery_completed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "mail_accounts",
        sa.Column(
            "discovery_attempt_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "mail_accounts",
        sa.Column(
            "next_discovery_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.add_column(
        "mail_accounts",
        sa.Column(
            "discovery_locked_by",
            UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.add_column(
        "mail_accounts",
        sa.Column(
            "discovery_locked_until",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "mail_accounts",
        sa.Column(
            "discovery_lease_version",
            sa.Integer(),
            nullable=False,
            server_default="1",
        ),
    )

    op.create_index(
        "idx_mail_accounts_discovery_pending",
        "mail_accounts",
        ["next_discovery_attempt_at", "connected_at"],
        unique=False,
        postgresql_where=sa.text("status = 'active' AND discovery_completed_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "idx_mail_accounts_discovery_pending",
        table_name="mail_accounts",
    )
    op.drop_column("mail_accounts", "discovery_lease_version")
    op.drop_column("mail_accounts", "discovery_locked_until")
    op.drop_column("mail_accounts", "discovery_locked_by")
    op.drop_column("mail_accounts", "next_discovery_attempt_at")
    op.drop_column("mail_accounts", "discovery_attempt_count")
    op.drop_column("mail_accounts", "discovery_completed_at")
