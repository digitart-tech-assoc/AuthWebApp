"""add email_verifications

Revision ID: 0025_email_verifications
Revises: 0024_memberships
Create Date: 2027-01-01

仮入会（otp_codes）と本入会（otp_records）の認証コードを、1 つのテーブルにまとめる（#367）。
発行済みのコードと認証の結果は移さない。デプロイの前にコードを受け取った人と、大学メールを認証してプロフィールを
まだ保存していない人は、認証をやり直す。古いテーブルは読み書きしなくなり、#370 で消す。
"""

from alembic import op


revision = "0025_email_verifications"
down_revision = "0024_memberships"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 対象は、仮入会なら申請、本入会と学生番号の変更なら人。対象が消えたら、コードも残さない
    op.execute(
        """
        CREATE TABLE email_verifications (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            join_request_id TEXT REFERENCES join_requests(id) ON DELETE CASCADE,
            person_id       UUID REFERENCES people(id) ON DELETE CASCADE,
            email           TEXT NOT NULL,
            code_hash       TEXT NOT NULL,
            attempt_count   INTEGER NOT NULL DEFAULT 0,
            expires_at      TIMESTAMPTZ NOT NULL,
            verified_at     TIMESTAMPTZ,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT email_verifications_target_check CHECK (num_nonnulls(join_request_id, person_id) = 1)
        )
        """
    )
    op.execute("CREATE INDEX idx_email_verifications_join_request_id ON email_verifications (join_request_id)")
    op.execute("CREATE INDEX idx_email_verifications_person_id ON email_verifications (person_id)")
    op.execute("ALTER TABLE email_verifications ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("DROP TABLE email_verifications")
