"""mark already verified join requests as verified

Revision ID: 0008_verified_join_requests
Revises: 0007_add_role_audit_logs
Create Date: 2026-12-17

#306 より前は、仮入会の認証に成功しても otp_codes.verified_at だけが更新され、
join_requests.status は pending のままだった。認証済みの申請（verified_at のある OTP を持つもの）を
verified に直す。スキーマは変えない（データだけの変更）。

downgrade では元に戻さない。#306 の後に認証された申請と見分けられないため（pending に戻すと、
認証済みの申請が再申請で上書きされる問題が再び起きる）。
"""

from __future__ import annotations

from alembic import op


revision = "0008_verified_join_requests"
down_revision = "0007_add_role_audit_logs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE join_requests AS jr
        SET status = 'verified', updated_at = now()
        WHERE jr.status = 'pending'
          AND EXISTS (
            SELECT 1 FROM otp_codes AS oc
            WHERE oc.join_request_id = jr.id AND oc.verified_at IS NOT NULL
          )
        """
    )


def downgrade() -> None:
    # 意図的に何もしない（理由は冒頭の説明を参照）
    pass
