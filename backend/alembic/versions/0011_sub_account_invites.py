"""add owner_discord_id and sub_account_invites

Revision ID: 0011_sub_account_invites
Revises: 0010_consolidate_schema
Create Date: 2026-12-25

サブアカウントと本アカウントの対応（user_memberships.owner_discord_id）と、招待リンクの状態を保存する（#340）。
"""

from __future__ import annotations

from alembic import op


revision = "0011_sub_account_invites"
down_revision = "0010_consolidate_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE user_memberships ADD COLUMN owner_discord_id TEXT")
    # 対応を持つのはサブアカウント側の sub_user の行だけ。自分自身は持ち主にできない
    op.execute(
        """
        ALTER TABLE user_memberships ADD CONSTRAINT user_memberships_owner_check
        CHECK (owner_discord_id IS NULL OR (membership_type = 'sub_user' AND owner_discord_id <> discord_id))
        """
    )
    op.execute(
        """
        CREATE INDEX idx_user_memberships_owner_discord_id ON user_memberships (owner_discord_id)
        WHERE owner_discord_id IS NOT NULL
        """
    )
    op.execute(
        """
        CREATE TABLE sub_account_invites (
            id                 TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT,
            token_hash         TEXT UNIQUE NOT NULL,
            issuer_discord_id  TEXT NOT NULL,
            expires_at         TIMESTAMPTZ NOT NULL,
            used_at            TIMESTAMPTZ,
            used_by_discord_id TEXT,
            created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT sub_account_invites_used_check CHECK ((used_at IS NULL) = (used_by_discord_id IS NULL))
        )
        """
    )
    op.execute("CREATE INDEX idx_sub_account_invites_issuer ON sub_account_invites (issuer_discord_id)")
    op.execute("ALTER TABLE sub_account_invites ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("DROP TABLE sub_account_invites")
    op.execute("ALTER TABLE user_memberships DROP COLUMN owner_discord_id")
