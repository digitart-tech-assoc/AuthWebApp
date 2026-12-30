"""add grade to student_profiles

Revision ID: 0011_student_grade
Revises: 0010_consolidate_schema
Create Date: 2026-12-25

学生プロフィールに学年を追加する（#350）。学生番号から計算できない人がいるため、NULL を許す。
既存の行は NULL のままにし、app/scripts/set_student_grades.py で一括で設定する。
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0011_student_grade"
down_revision = "0010_consolidate_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("student_profiles", sa.Column("grade", sa.SmallInteger(), nullable=True))
    op.create_check_constraint("ck_student_profiles_grade", "student_profiles", "grade BETWEEN 1 AND 4")


def downgrade() -> None:
    op.drop_constraint("ck_student_profiles_grade", "student_profiles", type_="check")
    op.drop_column("student_profiles", "grade")
