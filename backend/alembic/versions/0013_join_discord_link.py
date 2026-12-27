"""link join_requests to a Discord account

Revision ID: 0013_join_discord_link
Revises: 0012_sub_account_invites
Create Date: 2026-12-25

仮入会の申請に、「Discord で参加」で認可した Discord アカウントを結び付ける（#347）。
"""

from __future__ import annotations

from alembic import op


revision = "0013_join_discord_link"
down_revision = "0012_sub_account_invites"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE join_requests
            ADD COLUMN discord_id TEXT,
            ADD COLUMN discord_linked_at TIMESTAMPTZ,
            ADD COLUMN link_token_hash TEXT UNIQUE,
            ADD COLUMN link_token_expires_at TIMESTAMPTZ
        """
    )
    # 1 つの Discord アカウントが複数の申請（メールアドレス違い）に結び付くことを許すため、一意にはしない
    op.execute("CREATE INDEX idx_join_requests_discord_id ON join_requests (discord_id) WHERE discord_id IS NOT NULL")


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE join_requests
            DROP COLUMN link_token_expires_at,
            DROP COLUMN link_token_hash,
            DROP COLUMN discord_linked_at,
            DROP COLUMN discord_id
        """
    )
