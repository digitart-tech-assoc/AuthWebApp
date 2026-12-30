"""add year_end_rounds and year_end_responses

Revision ID: 0013_year_end
Revises: 0012_sub_account_invites
Create Date: 2026-12-25

3 月の進級・卒業の確認で、年度ごとの対象者と回答を保存する（#354）。
退学・転出の届け出は、確認を始めていない年度にも入るため、2 つのテーブルを外部キーで結ばない（#357）。
"""

from __future__ import annotations

from alembic import op


revision = "0013_year_end"
down_revision = "0012_sub_account_invites"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE year_end_rounds (
            fiscal_year SMALLINT PRIMARY KEY,
            closes_on   DATE NOT NULL,
            started_by  TEXT,
            started_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE year_end_responses (
            fiscal_year   SMALLINT NOT NULL,
            discord_id    TEXT NOT NULL,
            kind          TEXT CHECK (kind IN ('graduating', 'continuing', 'review')),
            grade_before  SMALLINT,
            answer        TEXT CHECK (answer IN ('graduate', 'graduate_school', 'stay', 'leave', 'other')),
            after_leaving TEXT CHECK (after_leaving IN ('obog', 'withdraw')),
            answered_at   TIMESTAMPTZ,
            PRIMARY KEY (fiscal_year, discord_id),
            CONSTRAINT year_end_responses_leaving_check
                CHECK ((after_leaving IS NOT NULL) = (answer IS NOT DISTINCT FROM 'leave')),
            CONSTRAINT year_end_responses_answered_check CHECK ((answer IS NULL) = (answered_at IS NULL))
        )
        """
    )
    for table in ("year_end_rounds", "year_end_responses"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("DROP TABLE year_end_responses")
    op.execute("DROP TABLE year_end_rounds")
