"""add people and discord_accounts

Revision ID: 0020_people
Revises: 0019_year_end_applied_at
Create Date: 2026-12-31

会員を「人」の単位で持つためのテーブルを追加し、今のテーブルから移す（#364）。
2 つのテーブルは、今のテーブルの内容から作り直せる。読み取りは今のテーブルのままで、書き込みだけを両方に行う。
マイグレーションからデプロイまでの間の変更は、デプロイの後に python -m app.scripts.sync_people --apply で反映する。
"""

from __future__ import annotations

from alembic import op


revision = "0020_people"
down_revision = "0019_year_end_applied_at"
branch_labels = None
depends_on = None


# joined_at は、参加中の人には移行の日時を仮に入れ、次の「Discord から同期」で Discord の参加日時に直す。
# 会員の記録があるのに guild_members にいない人は、退出済みとして left_at を入れる。退会かどうかは分からないため withdrawn_at は入れない
INSERT_ACCOUNTS = """
INSERT INTO discord_accounts (discord_id, is_admin, username, display_name, avatar, joined_at, left_at)
SELECT
    i.discord_id,
    EXISTS (SELECT 1 FROM user_memberships m WHERE m.discord_id = i.discord_id AND m.membership_type = 'admin'),
    g.username, g.display_name, g.avatar,
    CASE WHEN g.user_id IS NOT NULL THEN now() WHEN i.has_record THEN COALESCE(i.first_at, now()) END,
    CASE WHEN g.user_id IS NULL AND i.has_record THEN now() END
FROM (
    SELECT discord_id, bool_or(is_record) AS has_record, min(recorded_at) AS first_at
    FROM (
        SELECT user_id AS discord_id, FALSE AS is_record, NULL::TIMESTAMPTZ AS recorded_at FROM guild_members
        UNION ALL SELECT discord_id, TRUE, created_at FROM user_memberships
        UNION ALL SELECT owner_discord_id, TRUE, NULL FROM user_memberships WHERE owner_discord_id IS NOT NULL
        UNION ALL SELECT discord_id, TRUE, created_at FROM student_profiles
        UNION ALL SELECT discord_id, TRUE, created_at FROM paid_invitations
        UNION ALL SELECT discord_id, FALSE, NULL FROM users WHERE discord_id IS NOT NULL
        UNION ALL SELECT discord_id, FALSE, NULL FROM join_requests WHERE discord_id IS NOT NULL
        UNION ALL SELECT user_id, FALSE, NULL FROM role_member_assignments
    ) AS sources
    GROUP BY discord_id
) AS i
LEFT JOIN guild_members g ON g.user_id = i.discord_id
"""

# 会員種別（admin だけの人を除く）・プロフィール・支払い・申請のどれかがある人と、サブアカウントの持ち主に、人を 1 行ずつ作る。
# 同じ人かもしれない行を、推測でまとめない（必要なら管理者が統合する。#429）
INSERT_PEOPLE = """
WITH targets AS MATERIALIZED (
    SELECT a.discord_id, gen_random_uuid() AS person_id
    FROM discord_accounts a
    WHERE NOT EXISTS (
        SELECT 1 FROM user_memberships m WHERE m.discord_id = a.discord_id AND m.membership_type = 'sub_user'
    ) AND (
        EXISTS (SELECT 1 FROM user_memberships m WHERE m.discord_id = a.discord_id AND m.membership_type <> 'admin')
        OR EXISTS (SELECT 1 FROM user_memberships m WHERE m.owner_discord_id = a.discord_id)
        OR EXISTS (SELECT 1 FROM student_profiles p WHERE p.discord_id = a.discord_id)
        OR EXISTS (SELECT 1 FROM paid_invitations p WHERE p.discord_id = a.discord_id)
        OR EXISTS (SELECT 1 FROM join_requests j WHERE j.discord_id = a.discord_id)
    )
), inserted AS (
    INSERT INTO people (id) SELECT person_id FROM targets
)
UPDATE discord_accounts a SET person_id = t.person_id FROM targets t WHERE a.discord_id = t.discord_id
"""

LINK_SUB_ACCOUNTS = """
UPDATE discord_accounts a SET account_type = 'sub', person_id = o.person_id
FROM user_memberships m
JOIN discord_accounts o ON o.discord_id = m.owner_discord_id
WHERE m.membership_type = 'sub_user' AND m.discord_id = a.discord_id AND o.person_id IS NOT NULL
"""


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE people (
            id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            withdrawn_at TIMESTAMPTZ
        )
        """
    )
    op.execute(
        """
        CREATE TABLE discord_accounts (
            discord_id   TEXT PRIMARY KEY,
            person_id    UUID REFERENCES people(id) ON DELETE RESTRICT,
            account_type TEXT NOT NULL DEFAULT 'main' CHECK (account_type IN ('main', 'sub', 'former')),
            is_admin     BOOLEAN NOT NULL DEFAULT FALSE,
            username     TEXT,
            display_name TEXT,
            avatar       TEXT,
            joined_at    TIMESTAMPTZ,
            left_at      TIMESTAMPTZ,
            updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT discord_accounts_sub_person_check CHECK (account_type <> 'sub' OR person_id IS NOT NULL),
            CONSTRAINT discord_accounts_left_check CHECK (left_at IS NULL OR joined_at IS NOT NULL)
        )
        """
    )
    op.execute("CREATE INDEX idx_discord_accounts_person_id ON discord_accounts (person_id)")
    op.execute(
        """
        CREATE UNIQUE INDEX uq_discord_accounts_active_main ON discord_accounts (person_id)
        WHERE account_type = 'main' AND joined_at IS NOT NULL AND left_at IS NULL
        """
    )
    for table in ("people", "discord_accounts"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")

    # role_manifests にないロールの割当を消す（どのロールか分からず、画面にも出ない。#363）。
    # ロールが 1 件もない DB では、ロールをまだ取り込んでいないだけなので消さない
    op.execute(
        """
        DELETE FROM role_member_assignments a
        WHERE NOT EXISTS (SELECT 1 FROM role_manifests r WHERE r.role_id = a.role_id)
            AND EXISTS (SELECT 1 FROM role_manifests)
        """
    )
    op.execute(INSERT_ACCOUNTS)
    op.execute(INSERT_PEOPLE)
    op.execute(LINK_SUB_ACCOUNTS)


def downgrade() -> None:
    # 今のテーブルは変えていないため、消すだけで元に戻る（upgrade で消したロールの割当は戻らない）
    op.execute("DROP TABLE discord_accounts")
    op.execute("DROP TABLE people")
