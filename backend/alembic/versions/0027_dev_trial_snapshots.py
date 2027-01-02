"""add dev_trial_snapshots

Revision ID: 0027_dev_trial_snapshots
Revises: 0026_role_assignments
Create Date: 2027-01-02

開発環境で、自分のアカウントを使って本入会を試す間、元の記録を置いておくテーブルを追加する（#471）。
終わって元に戻すと、行は消える。本番の Backend は使わない。
"""

from alembic import op


revision = "0027_dev_trial_snapshots"
down_revision = "0026_role_assignments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE dev_trial_snapshots (
            discord_id       TEXT PRIMARY KEY,
            guild_id         TEXT NOT NULL,
            discord_role_ids TEXT[] NOT NULL,
            records          JSONB NOT NULL,
            created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("ALTER TABLE dev_trial_snapshots ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    # 元に戻していない人の記録を失わないよう、行が残っていれば止める
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM dev_trial_snapshots) THEN
                RAISE EXCEPTION 'dev_trial_snapshots is not empty';
            END IF;
        END $$
        """
    )
    op.execute("DROP TABLE dev_trial_snapshots")
