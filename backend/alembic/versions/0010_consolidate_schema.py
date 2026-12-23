"""make alembic the single source of the schema

Revision ID: 0010_consolidate_schema
Revises: 0009_member_survey_answers
Create Date: 2026-12-23

これまで init_db()（#361 で廃止）だけが作っていたテーブル・列・ビューを Alembic に移し、
空の DB に `alembic upgrade head` を実行するだけで Backend が動くようにする。

本番などにはすでに存在するため、次の方針で書く。
- ない場合だけ作る。既存の行・列・ビューの定義は変えない
- 例外は、init_db() と同じ user_memberships の外部キーの削除、RLS の有効化、ビューの security_invoker の指定

downgrade では何もしない。この migration が作ったものか、元からあったものかを見分けられず、
消すと本番に元からあるテーブルとデータを失うため。upgrade は何度適用しても失敗しない。
"""

from __future__ import annotations

from alembic import op


revision = "0010_consolidate_schema"
down_revision = "0009_member_survey_answers"
branch_labels = None
depends_on = None


CREATE_TABLES = {
    "users": """
        CREATE TABLE IF NOT EXISTS users (
            id         TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT,
            user_id    TEXT UNIQUE NOT NULL,
            discord_id TEXT UNIQUE,
            created_at TIMESTAMPTZ DEFAULT now(),
            updated_at TIMESTAMPTZ DEFAULT now()
        )
    """,
    "user_memberships": """
        CREATE TABLE IF NOT EXISTS user_memberships (
            discord_id      TEXT NOT NULL,
            membership_type TEXT NOT NULL
                CHECK (membership_type IN ('member', 'admin', 'pre_member', 'obog', 'sub_user')),
            assigned_by     TEXT,
            assigned_at     TIMESTAMPTZ DEFAULT now(),
            created_at      TIMESTAMPTZ DEFAULT now(),
            PRIMARY KEY (discord_id, membership_type)
        )
    """,
    "paid_invitations": """
        CREATE TABLE IF NOT EXISTS paid_invitations (
            id          TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT,
            discord_id  TEXT UNIQUE NOT NULL,
            user_id     TEXT,
            note        TEXT,
            expires_at  TIMESTAMPTZ,
            assigned_by TEXT,
            assigned_at TIMESTAMPTZ DEFAULT now(),
            created_at  TIMESTAMPTZ DEFAULT now()
        )
    """,
    "guild_members": """
        CREATE TABLE IF NOT EXISTS guild_members (
            user_id      TEXT PRIMARY KEY,
            username     TEXT NOT NULL,
            display_name TEXT,
            avatar       TEXT,
            updated_at   TIMESTAMPTZ DEFAULT now()
        )
    """,
    "role_member_assignments": """
        CREATE TABLE IF NOT EXISTS role_member_assignments (
            role_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            PRIMARY KEY (role_id, user_id)
        )
    """,
}

# 既存のビューは権限判定に使われているため、定義を置き換えない（なければ作る）
CREATE_VIEW_IF_MISSING = """
DO $$
BEGIN
    IF to_regclass('v_users_with_app_role') IS NULL THEN
        CREATE VIEW v_users_with_app_role
        WITH (security_invoker = on) AS
        SELECT
            u.id,
            u.user_id,
            u.discord_id,
            CASE
                WHEN EXISTS (SELECT 1 FROM user_memberships WHERE discord_id = u.discord_id AND membership_type = 'admin')
                    THEN 'admin'
                WHEN EXISTS (SELECT 1 FROM user_memberships WHERE discord_id = u.discord_id AND membership_type IN ('member', 'sub_user'))
                    THEN 'member'
                WHEN EXISTS (SELECT 1 FROM user_memberships WHERE discord_id = u.discord_id AND membership_type = 'obog')
                    THEN 'obog'
                WHEN EXISTS (SELECT 1 FROM user_memberships WHERE discord_id = u.discord_id AND membership_type = 'pre_member')
                    THEN 'pre_member'
                ELSE 'none'
            END AS app_role,
            u.created_at,
            u.updated_at
        FROM users u;
    END IF;
END $$
"""


def upgrade() -> None:
    op.execute("ALTER TABLE role_categories ADD COLUMN IF NOT EXISTS permissions BIGINT DEFAULT 0")
    op.execute("ALTER TABLE role_categories ADD COLUMN IF NOT EXISTS is_restricted BOOLEAN DEFAULT FALSE")
    op.execute("ALTER TABLE role_manifests ADD COLUMN IF NOT EXISTS is_our_bot BOOLEAN DEFAULT FALSE")

    for table, ddl in CREATE_TABLES.items():
        op.execute(ddl)
        # 0006 は実行時点の全テーブルが対象で、後から作るテーブルには効かないため明示する
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")

    # 古い定義にある guild_members への外部キーが残っていると、サーバーを退出した人の会員種別まで消えるため外す
    op.execute("ALTER TABLE user_memberships DROP CONSTRAINT IF EXISTS user_memberships_discord_id_fkey")
    op.execute("CREATE INDEX IF NOT EXISTS idx_user_memberships_discord_id ON user_memberships (discord_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_user_memberships_membership_type ON user_memberships (membership_type)")

    op.execute(CREATE_VIEW_IF_MISSING)
    # ビューは既定で所有者権限で動き RLS を素通りするため、既存のビューにも指定する
    op.execute("ALTER VIEW v_users_with_app_role SET (security_invoker = on)")


def downgrade() -> None:
    # 意図的に何もしない（理由は冒頭の説明を参照）
    pass
