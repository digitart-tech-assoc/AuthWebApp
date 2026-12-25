"""add role_push_baselines

Revision ID: 0012_role_push_baselines
Revises: 0011_role_is_locked
Create Date: 2026-12-25

最後の push の後に Discord にあったロールの値（基準値）を保存する（#323）。
基準値と Discord の現在の値を比べて、Discord で直接変更されたロールを検出する。
"""

from __future__ import annotations

from alembic import op


revision = "0012_role_push_baselines"
down_revision = "0011_role_is_locked"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE role_push_baselines (
            role_id     TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            color       TEXT NOT NULL,
            hoist       BOOLEAN NOT NULL,
            mentionable BOOLEAN NOT NULL,
            permissions BIGINT NOT NULL,
            pushed_at   TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("ALTER TABLE role_push_baselines ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("DROP TABLE role_push_baselines")
