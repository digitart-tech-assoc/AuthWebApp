"""add the answer before a leave notice to year_end_responses

Revision ID: 0018_year_end_before_leave
Revises: 0017_join_discord_link
Create Date: 2026-12-30

締め切り後の退学・転出の届け出を取り消したときに、締め切りまでに出した回答へ戻せるようにする（#357）。
"""

from __future__ import annotations

from alembic import op


revision = "0018_year_end_before_leave"
down_revision = "0017_join_discord_link"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE year_end_responses
            ADD COLUMN answer_before_leave TEXT
                CHECK (answer_before_leave IN ('graduate', 'graduate_school', 'stay', 'other')),
            ADD COLUMN answered_at_before_leave TIMESTAMPTZ,
            ADD CONSTRAINT year_end_responses_before_leave_check
                CHECK ((answer_before_leave IS NULL) = (answered_at_before_leave IS NULL))
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE year_end_responses
            DROP COLUMN answer_before_leave,
            DROP COLUMN answered_at_before_leave
        """
    )
