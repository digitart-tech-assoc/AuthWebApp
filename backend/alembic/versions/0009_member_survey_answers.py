"""add versioned answers to member_survey_responses

Revision ID: 0009_member_survey_answers
Revises: 0008_verified_join_requests
Create Date: 2026-12-17

本入会アンケートの 2027 年度版（#310）から、回答を設問キーごとの JSONB（answers）に入れ、
版（survey_version）で設問の定義を区別する。設問を変えるときは版を上げるだけで、列は追加しない。
仮入会の申請との照合の方法（match_method）もあわせて記録する（照合した申請の id は既存の join_request_id 列）。
2026 年度の設問ごとの列とデータはそのまま残す（survey_version が NULL の行が 2026 年度の回答）。
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0009_member_survey_answers"
down_revision = "0008_verified_join_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("member_survey_responses", sa.Column("survey_version", sa.Text(), nullable=True))
    op.add_column("member_survey_responses", sa.Column("match_method", sa.Text(), nullable=True))
    op.add_column("member_survey_responses", sa.Column("answers", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_check_constraint(
        "ck_member_survey_match_method",
        "member_survey_responses",
        "match_method IS NULL OR match_method IN ('email', 'name_department', 'none')",
    )
    op.create_index("idx_member_survey_version", "member_survey_responses", ["survey_version"])


def downgrade() -> None:
    op.drop_index("idx_member_survey_version", table_name="member_survey_responses")
    op.drop_constraint("ck_member_survey_match_method", "member_survey_responses", type_="check")
    op.drop_column("member_survey_responses", "answers")
    op.drop_column("member_survey_responses", "match_method")
    op.drop_column("member_survey_responses", "survey_version")
