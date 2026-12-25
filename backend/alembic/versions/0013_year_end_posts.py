"""add posting state to year_end_rounds

Revision ID: 0013_year_end_posts
Revises: 0012_year_end
Create Date: 2026-12-25

進級・卒業の確認で Discord に投稿したメッセージを記録し、二重の投稿を防ぐ（#355）。
"""

from __future__ import annotations

from alembic import op


revision = "0013_year_end_posts"
down_revision = "0012_year_end"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE year_end_rounds
            ADD COLUMN notice_message_id TEXT,
            ADD COLUMN question_message_id TEXT,
            ADD COLUMN posting_at TIMESTAMPTZ
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE year_end_rounds
            DROP COLUMN notice_message_id,
            DROP COLUMN question_message_id,
            DROP COLUMN posting_at
        """
    )
