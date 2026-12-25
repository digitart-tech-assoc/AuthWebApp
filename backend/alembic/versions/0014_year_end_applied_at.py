"""add applied_at to year_end_responses

Revision ID: 0014_year_end_applied_at
Revises: 0013_year_end_posts
Create Date: 2026-12-25

進級・卒業の一括反映で変更した人を記録し、同じ年度に 2 回反映しても二重に変えないようにする（#358）。
"""

from __future__ import annotations

from alembic import op


revision = "0014_year_end_applied_at"
down_revision = "0013_year_end_posts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE year_end_responses ADD COLUMN applied_at TIMESTAMPTZ")


def downgrade() -> None:
    op.execute("ALTER TABLE year_end_responses DROP COLUMN applied_at")
