"""add memberships and account_app_roles

Revision ID: 0024_memberships
Revises: 0023_request_columns
Create Date: 2027-01-01

会員種別を「人」の単位で、履歴も残して持つテーブルと、そこから権限を求めるビューを追加する（#368）。
権限の判定は、#369 で切り替えるまで user_memberships で行う。ビューは、新旧の差を確認するためだけに使う。
適用してからデプロイするまでの間の変更は、デプロイの後に python -m app.scripts.sync_people --apply で合わせる。
"""

from alembic import op


revision = "0024_memberships"
down_revision = "0023_request_columns"
branch_labels = None
depends_on = None

# 埋める内容は app/db/membership_history.py と同じ。適用済みのマイグレーションがアプリの変更に左右されないよう、独立させる
INSERT_MEMBERSHIPS = """
INSERT INTO memberships (person_id, status, source, granted_by, started_at)
SELECT DISTINCT ON (a.person_id)
    a.person_id, m.membership_type, 'migration', NULLIF(NULLIF(m.assigned_by, 'P'), 'dev-switcher'),
    COALESCE(m.assigned_at, m.created_at, now())
FROM discord_accounts a
JOIN user_memberships m ON m.discord_id = a.discord_id
WHERE a.account_type = 'main' AND a.person_id IS NOT NULL AND m.membership_type IN ('member', 'obog', 'pre_member')
ORDER BY a.person_id, CASE m.membership_type WHEN 'member' THEN 1 WHEN 'obog' THEN 2 ELSE 3 END, m.assigned_at, a.discord_id
"""

# 在学生は卒業予定年の 3 月 31 日、入学見込みは申請した年の 4 月 30 日。
# 計算できない人と、始まる前の日になる人は、始まった年度の翌年度の 4 月 30 日
SET_EXPIRATIONS = """
UPDATE memberships t SET expires_at = CASE
    WHEN c.by_request >= t.started_at THEN c.by_request
    ELSE make_timestamptz(
        extract(year FROM (t.started_at AT TIME ZONE 'Asia/Tokyo') - interval '3 months')::int + 1, 4, 30, 23, 59, 59, 'Asia/Tokyo'
    ) END
FROM (
    SELECT s.id, CASE
        WHEN r.form_type = 'aoyama-student' AND lower(trim(r.email)) ~ '^[acd][a-z0-9]{2}[0-9]{2}[a-z0-9]{3}@aoyama[.]ac[.]jp$'
            THEN make_timestamptz(
                2000 + substr(lower(trim(r.email)), 4, 2)::int
                    + CASE left(lower(trim(r.email)), 1) WHEN 'a' THEN 4 WHEN 'c' THEN 2 ELSE 3 END,
                3, 31, 23, 59, 59, 'Asia/Tokyo'
            )
        WHEN r.form_type = 'prospective-student'
            THEN make_timestamptz(extract(year FROM r.created_at AT TIME ZONE 'Asia/Tokyo')::int, 4, 30, 23, 59, 59, 'Asia/Tokyo')
        END AS by_request
    FROM memberships s
    LEFT JOIN LATERAL (
        SELECT email, form_type, created_at FROM join_requests j WHERE j.person_id = s.person_id
        ORDER BY discord_linked_at DESC NULLS LAST, updated_at DESC, id LIMIT 1
    ) r ON true
    WHERE s.status = 'pre_member'
) c
WHERE c.id = t.id
"""


def upgrade() -> None:
    # granted_by は Discord ID（ない場合は Supabase のユーザー ID）。退会した管理者の ID を消せるよう NULL を許す（#428）
    op.execute(
        """
        CREATE TABLE memberships (
            id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            person_id  UUID NOT NULL REFERENCES people(id) ON DELETE RESTRICT,
            status     TEXT NOT NULL,
            source     TEXT NOT NULL,
            granted_by TEXT,
            started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            expires_at TIMESTAMPTZ,
            ended_at   TIMESTAMPTZ,
            end_reason TEXT,
            CONSTRAINT memberships_status_check CHECK (status IN ('pre_member', 'member', 'obog')),
            CONSTRAINT memberships_expires_check CHECK (expires_at IS NULL OR status = 'pre_member'),
            CONSTRAINT memberships_ended_check CHECK ((ended_at IS NULL) = (end_reason IS NULL) AND ended_at >= started_at)
        )
        """
    )
    op.execute("CREATE INDEX idx_memberships_person_id ON memberships (person_id)")
    # 終了していない行は 1 人 1 つ。期限が切れただけの行も含む（一意制約の条件には現在の日時を使えないため）
    op.execute("CREATE UNIQUE INDEX uq_memberships_active ON memberships (person_id) WHERE ended_at IS NULL")
    op.execute("ALTER TABLE memberships ENABLE ROW LEVEL SECURITY")
    op.execute(INSERT_MEMBERSHIPS)
    op.execute(SET_EXPIRATIONS)
    op.execute(
        """
        CREATE VIEW account_app_roles WITH (security_invoker = on) AS
        SELECT a.discord_id, CASE
            WHEN a.is_admin AND a.account_type <> 'former' AND a.joined_at IS NOT NULL AND a.left_at IS NULL THEN 'admin'
            WHEN a.account_type = 'sub' AND m.status IN ('member', 'obog') THEN 'sub_user'
            WHEN a.account_type = 'main' AND m.status IS NOT NULL THEN m.status
            ELSE 'none'
        END AS app_role
        FROM discord_accounts a
        LEFT JOIN memberships m ON m.person_id = a.person_id AND m.ended_at IS NULL
            AND (m.expires_at IS NULL OR m.expires_at > now())
        """
    )


def downgrade() -> None:
    op.execute("DROP VIEW account_app_roles")
    op.execute("DROP TABLE memberships")
