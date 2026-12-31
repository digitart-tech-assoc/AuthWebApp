"""move join_requests metadata to columns, unify survey answers, and add constraints

Revision ID: 0023_request_columns
Revises: 0022_person_links
Create Date: 2026-12-31

申請の metadata のうち、検索と集計に使う項目と、認証待ちの再申請の内容を列に移す（#366）。
2026 年度のアンケートの回答を answers にまとめ、版を 2026-v1 とする。
metadata のキーと、2026 年度の設問ごとの列は、#370 で消すまで残す。
適用してからデプロイするまでの間に古いコードが書いた申請は、app.scripts.sync_people で列に移す。
"""

from alembic import op


revision = "0023_request_columns"
down_revision = "0022_person_links"
branch_labels = None
depends_on = None

TEXT_KEYS = ("student_id", "department", "src")

# metadata は、本番では json 型、開発環境では jsonb 型
MOVE_METADATA = f"""
UPDATE join_requests SET
    {", ".join(
        f"{key} = CASE WHEN jsonb_typeof(metadata::jsonb -> '{key}') = 'string' THEN NULLIF(metadata::jsonb ->> '{key}', '') END"
        for key in TEXT_KEYS
    )},
    pending_application = CASE WHEN jsonb_typeof(metadata::jsonb -> 'pending_application') = 'object'
        THEN (metadata::jsonb -> 'pending_application')::json END
"""

# 答えなかった設問は、2027 年度の版と同じく null にする
MOVE_ANSWERS = """
UPDATE member_survey_responses SET survey_version = '2026-v1', answers = jsonb_build_object(
    'digitart_channels', NULLIF(digitart_channels, '[]'::jsonb),
    'digitart_channels_other', NULLIF(digitart_channels_other, ''),
    'circle_search_channels', NULLIF(circle_search_channels, '[]'::jsonb),
    'circle_search_other', NULLIF(circle_search_other, ''),
    'discord_invite_source', NULLIF(discord_invite_source, ''),
    'discord_invite_other', NULLIF(discord_invite_other, ''),
    'interested_fields', NULLIF(interested_fields, '[]'::jsonb),
    'interested_fields_other', NULLIF(interested_fields_other, ''),
    'motivations', NULLIF(motivations, '[]'::jsonb),
    'motivations_other', NULLIF(motivations_other, '')
)
WHERE survey_version IS NULL
"""

# 新しいコードは、列に移した項目を metadata に書かないため、取り消すときに戻す
RESTORE_METADATA = """
UPDATE join_requests SET metadata = COALESCE(metadata::jsonb, '{}'::jsonb) || jsonb_strip_nulls(jsonb_build_object(
    'student_id', student_id, 'department', department, 'src', src
)) || CASE WHEN pending_application IS NULL THEN '{}'::jsonb
    ELSE jsonb_build_object('pending_application', pending_application) END
WHERE student_id IS NOT NULL OR department IS NOT NULL OR src IS NOT NULL OR pending_application IS NOT NULL
"""


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE join_requests
            ADD COLUMN student_id TEXT,
            ADD COLUMN department TEXT,
            ADD COLUMN src TEXT,
            ADD COLUMN pending_application JSON
        """
    )
    op.execute(MOVE_METADATA)
    op.execute("ALTER TABLE join_requests ADD CONSTRAINT ck_join_requests_status CHECK (status IN ('pending', 'verified'))")
    op.execute("CREATE UNIQUE INDEX uq_join_requests_email_lower ON join_requests (lower(email))")

    # 形式は、プロフィールの API の入力の検証（app/api/v1/student.py）と同じ
    op.execute(
        """
        ALTER TABLE student_profiles ADD CONSTRAINT ck_student_profiles_student_number
        CHECK (student_number ~ '^([Aa]?[0-9]{7}|[1234S][A-Za-z0-9]{7})$')
        """
    )
    op.execute("CREATE UNIQUE INDEX uq_student_profiles_student_number ON student_profiles (upper(student_number))")

    op.execute(MOVE_ANSWERS)
    op.execute("ALTER TABLE member_survey_responses ALTER survey_version SET NOT NULL, ALTER answers SET NOT NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE member_survey_responses ALTER survey_version DROP NOT NULL, ALTER answers DROP NOT NULL")
    op.execute("UPDATE member_survey_responses SET survey_version = NULL, answers = NULL WHERE survey_version = '2026-v1'")
    op.execute("DROP INDEX uq_student_profiles_student_number")
    op.execute("ALTER TABLE student_profiles DROP CONSTRAINT ck_student_profiles_student_number")
    op.execute("DROP INDEX uq_join_requests_email_lower")
    op.execute("ALTER TABLE join_requests DROP CONSTRAINT ck_join_requests_status")
    op.execute(RESTORE_METADATA)
    op.execute(
        """
        ALTER TABLE join_requests
            DROP COLUMN student_id, DROP COLUMN department, DROP COLUMN src, DROP COLUMN pending_application
        """
    )
