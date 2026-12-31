"""add person_id to student_profiles, join_requests and member_survey_responses

Revision ID: 0022_person_links
Revises: 0021_payments
Create Date: 2026-12-31

プロフィール・仮入会の申請・本入会のアンケートを、人（people）に結び付ける（#366）。
適用してからデプロイするまでの間に古いコードが書いた行は、app.scripts.sync_people で埋める。
そのため、student_profiles.person_id も NULL を許す（#370 で NOT NULL にする）。
"""

from alembic import op


revision = "0022_person_links"
down_revision = "0021_payments"
branch_labels = None
depends_on = None

TABLES = ("student_profiles", "join_requests", "member_survey_responses")

LINK_PROFILES = """
UPDATE student_profiles p SET person_id = a.person_id
FROM discord_accounts a WHERE a.discord_id = p.discord_id
"""

LINK_REQUESTS_BY_DISCORD_ID = """
UPDATE join_requests j SET person_id = a.person_id
FROM discord_accounts a WHERE a.discord_id = j.discord_id
"""

# #347 より前の申請は Discord ID を持たないため、両方で確認が済んだ大学メールで探す。1 人に決まるものだけを結び付ける
LINK_REQUESTS_BY_EMAIL = """
UPDATE join_requests j SET person_id = p.person_id
FROM student_profiles p
WHERE j.discord_id IS NULL AND j.status = 'verified' AND p.email_verified AND lower(p.email_aoyama) = lower(j.email)
    AND NOT EXISTS (
        SELECT 1 FROM student_profiles o
        WHERE o.id <> p.id AND o.email_verified AND lower(o.email_aoyama) = lower(j.email)
    )
"""

# 同じ人が同じ版に 2 回答えていれば、最後の回答だけを結び付ける。2026 年度の回答は版が NULL のため、= では比べられない
LINK_SURVEYS = """
UPDATE member_survey_responses s SET person_id = p.person_id
FROM student_profiles p
WHERE p.id = s.profile_id AND NOT EXISTS (
    SELECT 1 FROM member_survey_responses o
    WHERE o.profile_id = s.profile_id AND o.survey_version IS NOT DISTINCT FROM s.survey_version AND o.id > s.id
)
"""


def upgrade() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ADD COLUMN person_id UUID REFERENCES people(id) ON DELETE RESTRICT")
    op.execute(LINK_PROFILES)
    op.execute(LINK_REQUESTS_BY_DISCORD_ID)
    op.execute(LINK_REQUESTS_BY_EMAIL)
    op.execute(LINK_SURVEYS)
    op.execute("ALTER TABLE student_profiles ADD CONSTRAINT uq_student_profiles_person_id UNIQUE (person_id)")
    op.execute("CREATE INDEX idx_join_requests_person_id ON join_requests (person_id)")
    # person_id が NULL の行（本人を特定できない回答）は、重複とみなさない
    op.execute(
        "ALTER TABLE member_survey_responses ADD CONSTRAINT uq_member_survey_person_version UNIQUE (person_id, survey_version)"
    )


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} DROP COLUMN person_id")
