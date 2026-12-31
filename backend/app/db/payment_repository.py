"""役割: 入会費の支払い記録（payments）の登録・取り消しと、その履歴（#349、#365）

支払いは「人」の単位で持ち、取り消しても行を消さない。記録と取り消しは、同じトランザクションで role_audit_logs にも残す。
メモと取り消しの理由は自由記述のため、アプリのログ・エラーには出さない。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.core.config import MembershipType
from app.core.exceptions import PaymentRecordError
from app.db.audit_repository import (
	ACTION_CREATE,
	ACTION_DELETE,
	SYSTEM_DB,
	TARGET_PAID_INVITATION,
	AuditContext,
	AuditLog,
	insert_audit_logs,
)
from app.db.connection import _connect, _log_db_access, retry_on_deadlock
from app.db.membership_assignment_repository import lock_memberships
from app.db.people_repository import ensure_person, sync_people

# 本入会が済んだ人の種別。卒業して OB/OG になった人も、入会費を使って入会しているため含める
_JOINED_TYPES = [MembershipType.MEMBER, MembershipType.OBOG]


def _isoformat(value: datetime | None) -> str | None:
	return value.isoformat() if value else None


def _has_joined(cur: Any, discord_id: str) -> bool:
	"""アカウントの人が、本入会を済ませているか"""
	cur.execute(
		"""
		SELECT 1 FROM discord_accounts a
		JOIN discord_accounts b ON b.person_id = a.person_id
		JOIN user_memberships m ON m.discord_id = b.discord_id
		WHERE a.discord_id = %s AND m.membership_type = ANY(%s) LIMIT 1
		""",
		(discord_id, _JOINED_TYPES),
	)
	return cur.fetchone() is not None


def insert_payment(
	cur: Any, discord_id: str, note: str | None, recorded_by: str, audit: AuditContext | None,
) -> datetime | None:
	"""呼び出し元のトランザクションで支払いを記録し、記録の日時を返す。取り消していない記録があれば、何もせず None を返す。"""
	person_id = ensure_person(cur, discord_id)
	cur.execute(
		"""
		INSERT INTO payments (person_id, note, recorded_by)
		VALUES (%s, %s, %s)
		ON CONFLICT (person_id) WHERE voided_at IS NULL DO NOTHING
		RETURNING recorded_at
		""",
		(person_id, note, recorded_by),
	)
	row = cur.fetchone()
	if row is None:
		return None
	insert_audit_logs(
		cur, audit, [AuditLog(SYSTEM_DB, TARGET_PAID_INVITATION, discord_id, ACTION_CREATE, after={"note": note})],
	)
	return row[0]


@retry_on_deadlock
def register_paid_invitation(
	discord_id: str,
	note: str | None = None,
	assigned_by: str | None = None,
	audit: AuditContext | None = None,
) -> dict[str, Any]:
	"""入会費の支払いを記録する。

	すでに記録がある人は PaymentRecordError（already_recorded）とし、上書きしない。
	上書きすると、記録した人が入れ替わり、取り消せる人が変わるため。
	サブアカウントの登録（支払いのある人を拒否する）と並行しないよう、同じロック（lock_memberships）を取る。

	Args:
		discord_id: 支払った人の Discord ID
		note: 支払い方法などのメモ
		assigned_by: 記録した admin の Discord ID（ない場合は Supabase のユーザー ID）
		audit: 記録を残す監査ログの文脈
	"""
	recorded_by = assigned_by or "unknown"
	_log_db_access("register_paid_invitation", {})

	with _connect() as conn:
		with conn.cursor() as cur:
			lock_memberships(cur)
			recorded_at = insert_payment(cur, discord_id, note, recorded_by, audit)
			if recorded_at is None:
				raise PaymentRecordError("already_recorded")
			sync_people(cur, [discord_id])
			conn.commit()

	return {
		"discord_id": discord_id,
		"created": True,
		"assigned_at": _isoformat(recorded_at),
		"assigned_by": recorded_by,
	}


@retry_on_deadlock
def cancel_paid_invitation(discord_id: str, reason: str, actor_ids: set[str], audit: AuditContext) -> None:
	"""入会費の支払い記録を取り消す。行は消さず、取り消した人・日時・理由を残す。

	取り消せるのは、記録した admin 本人だけ。本入会が済んだ人の記録は取り消せない。
	本会員化も同じロック（lock_memberships）を取るため、確認の後に本入会が済むことはない。

	Args:
		actor_ids: 操作する admin の Discord ID と Supabase のユーザー ID（recorded_by にはどちらかが入っている）
	"""
	_log_db_access("cancel_paid_invitation", {})
	with _connect() as conn:
		with conn.cursor() as cur:
			lock_memberships(cur)
			cur.execute(
				"""
				SELECT p.id, p.note, p.recorded_by, p.recorded_at
				FROM payments p JOIN discord_accounts a ON a.person_id = p.person_id
				WHERE a.discord_id = %s AND p.voided_at IS NULL
				FOR UPDATE OF p
				""",
				(discord_id,),
			)
			row = cur.fetchone()
			if row is None:
				raise PaymentRecordError("not_recorded")
			payment_id, note, recorded_by, recorded_at = row
			if recorded_by not in actor_ids:
				raise PaymentRecordError("not_recorder")
			if _has_joined(cur, discord_id):
				raise PaymentRecordError("already_joined")

			cur.execute(
				"UPDATE payments SET voided_at = now(), voided_by = %s, void_reason = %s WHERE id = %s",
				(audit.actor_discord_id or audit.actor_sub, reason, payment_id),
			)
			# payment_id があることで、旧テーブルでの取り消しと見分ける（app/db/payment_import.py）
			before = {
				"payment_id": str(payment_id), "note": note, "assigned_by": recorded_by, "assigned_at": _isoformat(recorded_at),
			}
			insert_audit_logs(
				cur,
				audit,
				[AuditLog(SYSTEM_DB, TARGET_PAID_INVITATION, discord_id, ACTION_DELETE, before=before, after={"reason": reason})],
			)
			conn.commit()


def get_paid_invitation_history(discord_id: str, actor_ids: set[str]) -> dict[str, Any]:
	"""支払いの記録と取り消しの履歴（新しい順）と、操作する admin が今の記録を取り消せるかを返す。

	操作した人の名前は guild_members の値で、サーバーを抜けた人などは None になる。
	"""
	_log_db_access("get_paid_invitation_history", {})
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				SELECT p.note, p.recorded_by, p.recorded_at, COALESCE(r.display_name, r.username),
					p.voided_at, p.void_reason, COALESCE(v.display_name, v.username)
				FROM payments p
				JOIN discord_accounts a ON a.person_id = p.person_id
				LEFT JOIN guild_members r ON r.user_id = p.recorded_by
				LEFT JOIN guild_members v ON v.user_id = p.voided_by
				WHERE a.discord_id = %s
				ORDER BY p.recorded_at DESC
				""",
				(discord_id,),
			)
			rows = cur.fetchall()
			can_cancel = (
				any(voided_at is None and recorded_by in actor_ids for _, recorded_by, _, _, voided_at, _, _ in rows)
				and not _has_joined(cur, discord_id)
			)

	events: list[tuple[datetime, str, str | None, str | None, str | None]] = []
	for note, _, recorded_at, recorder, voided_at, reason, voider in rows:
		if voided_at is not None:
			# 取り消しの行では、取り消した記録のメモ
			events.append((voided_at, "canceled", note, reason, voider))
		events.append((recorded_at, "recorded", note, None, recorder))
	events.sort(key=lambda event: event[0], reverse=True)
	return {
		"can_cancel": can_cancel,
		"history": [
			{"occurred_at": _isoformat(occurred_at), "action": action, "note": note, "reason": reason, "actor_name": actor_name}
			for occurred_at, action, note, reason, actor_name in events
		],
	}
