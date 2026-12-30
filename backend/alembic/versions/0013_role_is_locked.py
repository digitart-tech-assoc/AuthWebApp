"""add is_locked to role_manifests

Revision ID: 0013_role_is_locked
Revises: 0012_sub_account_invites
Create Date: 2026-12-25

position をカテゴリ内の順序として扱うため、Bot の最上位ロール以上のロールかどうかを列で持つ（#327）。
初期値は、今の position と Bot のロールの position を比べて決める。正確な値は、次の push で Discord に合わせて更新する。
"""

from __future__ import annotations

from alembic import op


revision = "0013_role_is_locked"
down_revision = "0012_sub_account_invites"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE role_manifests ADD COLUMN is_locked BOOLEAN NOT NULL DEFAULT FALSE")
    # Bot のロールは is_our_bot を優先し、なければ名前が bot のロールとする（変更前の画面と同じ決め方）
    op.execute(
        """
        UPDATE role_manifests SET is_locked = TRUE
        WHERE position >= (
            SELECT position FROM role_manifests
            WHERE is_our_bot OR lower(name) = 'bot'
            ORDER BY COALESCE(is_our_bot, FALSE) DESC, position DESC
            LIMIT 1
        )
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE role_manifests DROP COLUMN is_locked")
