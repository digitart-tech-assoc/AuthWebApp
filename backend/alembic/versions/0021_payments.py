"""add payments

Revision ID: 0021_payments
Revises: 0020_people
Create Date: 2026-12-31

入会費の支払いを「人」の単位で持ち、取り消しも行に残すテーブルを追加して、paid_invitations から移す（#365）。
Backend は payments だけを読み書きする。paid_invitations は変えず、#370 で削除するまで残す。
マイグレーションからデプロイまでの間の記録と取り消しは、デプロイの後に python -m app.scripts.sync_people --apply で取り込む。
"""

from __future__ import annotations

from alembic import op


revision = "0021_payments"
down_revision = "0020_people"
branch_labels = None
depends_on = None


# 移す行の ID は元の行の ID から決める。取り込みを再実行しても、取り消した支払いや別の人に移した支払いが増えないようにするため。
# この移行と app/db/payment_import.py で同じ決め方をする（適用済みのマイグレーションは、アプリの変更に左右されないよう独立させる）。
ENSURE_ACCOUNTS = """
INSERT INTO discord_accounts (discord_id)
SELECT discord_id FROM paid_invitations
UNION
SELECT target_id FROM role_audit_logs WHERE target_type = 'paid_invitation' AND action = 'delete'
ON CONFLICT (discord_id) DO NOTHING
"""

ENSURE_PEOPLE = """
WITH targets AS MATERIALIZED (
    SELECT a.discord_id, gen_random_uuid() AS person_id
    FROM discord_accounts a
    WHERE a.person_id IS NULL AND (
        EXISTS (SELECT 1 FROM paid_invitations p WHERE p.discord_id = a.discord_id)
        OR EXISTS (
            SELECT 1 FROM role_audit_logs l
            WHERE l.target_type = 'paid_invitation' AND l.action = 'delete' AND l.target_id = a.discord_id
        )
    )
), inserted AS (
    INSERT INTO people (id) SELECT person_id FROM targets
)
UPDATE discord_accounts a SET person_id = t.person_id, updated_at = now()
FROM targets t WHERE a.discord_id = t.discord_id
"""

# 監査ログにある、取り消し済みの支払い（#349）
INSERT_VOIDED = """
INSERT INTO payments (id, person_id, note, recorded_by, recorded_at, voided_by, voided_at, void_reason)
SELECT md5(l.id)::uuid, a.person_id, l.before->>'note', l.before->>'assigned_by',
    COALESCE((l.before->>'assigned_at')::timestamptz, l.occurred_at),
    COALESCE(l.actor_discord_id, l.actor_sub), l.occurred_at, l.after->>'reason'
FROM role_audit_logs l
JOIN discord_accounts a ON a.discord_id = l.target_id
WHERE l.target_type = 'paid_invitation' AND l.action = 'delete'
"""

# サブアカウントの名義の支払いは、持ち主の人の支払いになる。同じ人に 2 件以上あれば、最初の 1 件だけを有効にする
INSERT_PAYMENTS = """
INSERT INTO payments (id, person_id, note, recorded_by, recorded_at, voided_at, void_reason)
SELECT id, person_id, note, assigned_by, recorded_at,
    CASE WHEN rank > 1 THEN now() END,
    CASE WHEN rank > 1 THEN '同じ人の支払いが重複していたため（#365 の移行）' END
FROM (
    SELECT s.*, row_number() OVER (PARTITION BY s.person_id ORDER BY s.recorded_at, s.id) AS rank
    FROM (
        SELECT md5(p.id)::uuid AS id, a.person_id, p.note, p.assigned_by,
            COALESCE(p.assigned_at, p.created_at, now()) AS recorded_at
        FROM paid_invitations p
        JOIN discord_accounts a ON a.discord_id = p.discord_id
    ) AS s
) AS ranked
"""


def upgrade() -> None:
    # recorded_by は、退会した管理者の Discord ID を消せるよう NULL を許す（#428）
    op.execute(
        """
        CREATE TABLE payments (
            id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            person_id   UUID NOT NULL REFERENCES people(id) ON DELETE RESTRICT,
            note        TEXT,
            recorded_by TEXT,
            recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            voided_by   TEXT,
            voided_at   TIMESTAMPTZ,
            void_reason TEXT,
            CONSTRAINT payments_void_check CHECK (voided_at IS NOT NULL OR (voided_by IS NULL AND void_reason IS NULL))
        )
        """
    )
    op.execute("CREATE INDEX idx_payments_person_id ON payments (person_id)")
    op.execute("CREATE UNIQUE INDEX uq_payments_active ON payments (person_id) WHERE voided_at IS NULL")
    op.execute("ALTER TABLE payments ENABLE ROW LEVEL SECURITY")

    op.execute(ENSURE_ACCOUNTS)
    op.execute(ENSURE_PEOPLE)
    op.execute(INSERT_VOIDED)
    op.execute(INSERT_PAYMENTS)


def downgrade() -> None:
    # paid_invitations は変えていない。ただし、切り替えた後に payments だけに書いた記録と取り消しは失われる
    op.execute("DROP TABLE payments")
