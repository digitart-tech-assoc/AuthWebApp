"""add role_assignments

Revision ID: 0026_role_assignments
Revises: 0025_email_verifications
Create Date: 2027-01-02

会員種別と admin 以外のロールの割当を持つテーブルを追加する（#369）。会員種別と admin のロールは、memberships などから計算する。
どのロールが会員種別のものかは環境変数で決まり、DB からは分からないため、ここでは行を入れない。
デプロイの後に python -m app.scripts.sync_people --apply で、role_member_assignments から写す。読み取りには、まだ使わない。
"""

from alembic import op


revision = "0026_role_assignments"
down_revision = "0025_email_verifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 本番には、使っていない同じ名前の古いテーブルが残っている。空であることを確かめてから消す
    op.execute(
        """
        DO $$
        BEGIN
            IF to_regclass('public.role_assignments') IS NOT NULL THEN
                IF EXISTS (SELECT 1 FROM public.role_assignments) THEN
                    RAISE EXCEPTION 'role_assignments is not empty';
                END IF;
                DROP TABLE public.role_assignments;
            END IF;
        END $$
        """
    )
    op.execute(
        """
        CREATE TABLE role_assignments (
            role_id    TEXT NOT NULL REFERENCES role_manifests(role_id) ON UPDATE CASCADE ON DELETE CASCADE,
            discord_id TEXT NOT NULL REFERENCES discord_accounts(discord_id) ON DELETE CASCADE,
            PRIMARY KEY (role_id, discord_id)
        )
        """
    )
    op.execute("CREATE INDEX idx_role_assignments_discord_id ON role_assignments (discord_id)")
    op.execute("ALTER TABLE role_assignments ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("DROP TABLE role_assignments")
