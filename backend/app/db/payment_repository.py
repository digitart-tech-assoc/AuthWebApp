"""役割: 入会費の支払い記録（paid_invitations）の登録・取り消しと、その履歴（#349）

記録と取り消しは、変更と同じトランザクションで role_audit_logs に残す。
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
from app.db.people_repository import sync_people

# 本入会が済んだ人の種別。卒業して OB/OG になった人も、入会費を使って入会しているため含める
_JOINED_TYPES = [MembershipType.MEMBER, MembershipType.OBOG]


def payment_recorded_log(discord_id: str, note: str | None) -> AuditLog:
	"""支払いを記録したことの監査ログ"""
	return AuditLog(SYSTEM_DB, TARGET_PAID_INVITATION, discord_id, ACTION_CREATE, after={"note": note})


def _isoformat(value: datetime | None) -> str | None:
	return value.isoformat() if value else None


def _has_joined(cur: Any, discord_id: str) -> bool:
	cur.execute(
		"SELECT 1 FROM user_memberships WHERE discord_id = %s AND membership_type = ANY(%s) LIMIT 1",
		(discord_id, _JOINED_TYPES),
	)
	return cur.fetchone() is not None


def register_paid_invitation(
	discord_id: str,
	note: str | None = None,
	assigned_by: str | None = None,
	audit: AuditContext | None = None,
) -> dict[str, Any]:
	"""入会費の支払いを記録する。

	すでに記録がある人は PaymentRecordError（already_recorded）とし、上書きしない。
	上書きすると、記録した人が入れ替わり、取り消せる人が変わるため。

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
			cur.execute(
				"""
				INSERT INTO paid_invitations (discord_id, note, assigned_by)
				VALUES (%s, %s, %s)
				ON CONFLICT (discord_id) DO NOTHING
				RETURNING assigned_at
				""",
				(discord_id, note, recorded_by),
			)
			row = cur.fetchone()
			if row is None:
				raise PaymentRecordError("already_recorded")
			insert_audit_logs(cur, audit, [payment_recorded_log(discord_id, note)])
			sync_people(cur, [discord_id])
			conn.commit()

	return {
		"discord_id": discord_id,
		"created": True,
		"assigned_at": _isoformat(row[0]),
		"assigned_by": recorded_by,
	}


@retry_on_deadlock
def cancel_paid_invitation(discord_id: str, reason: str, actor_ids: set[str], audit: AuditContext) -> None:
	"""入会費の支払い記録を取り消す。

	取り消せるのは、記録した admin 本人だけ。本入会が済んだ人の記録は取り消せない。
	本会員化も同じロック（lock_memberships）を取るため、確認の後に本入会が済むことはない。

	Args:
		actor_ids: 操作する admin の Discord ID と Supabase のユーザー ID（assigned_by にはどちらかが入っている）
	"""
	_log_db_access("cancel_paid_invitation", {})
	with _connect() as conn:
		with conn.cursor() as cur:
			lock_memberships(cur)
			cur.execute(
				"SELECT note, assigned_by, assigned_at FROM paid_invitations WHERE discord_id = %s FOR UPDATE",
				(discord_id,),
			)
			row = cur.fetchone()
			if row is None:
				raise PaymentRecordError("not_recorded")
			note, recorded_by, recorded_at = row
			if recorded_by not in actor_ids:
				raise PaymentRecordError("not_recorder")
			if _has_joined(cur, discord_id):
				raise PaymentRecordError("already_joined")

			cur.execute("DELETE FROM paid_invitations WHERE discord_id = %s", (discord_id,))
			before = {"note": note, "assigned_by": recorded_by, "assigned_at": _isoformat(recorded_at)}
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
			cur.execute("SELECT assigned_by FROM paid_invitations WHERE discord_id = %s", (discord_id,))
			row = cur.fetchone()
			can_cancel = row is not None and row[0] in actor_ids and not _has_joined(cur, discord_id)
			cur.execute(
				"""
				SELECT log.occurred_at, log.action, log.before, log.after, COALESCE(gm.display_name, gm.username)
				FROM role_audit_logs log
				LEFT JOIN guild_members gm ON gm.user_id = log.actor_discord_id
				WHERE log.target_type = %s AND log.target_id = %s
				ORDER BY log.occurred_at DESC
				""",
				(TARGET_PAID_INVITATION, discord_id),
			)
			rows = cur.fetchall()
	return {
		"can_cancel": can_cancel,
		"history": [
			{
				"occurred_at": _isoformat(occurred_at),
				"action": "canceled" if action == ACTION_DELETE else "recorded",
				# 取り消しの行では、取り消した記録のメモ
				"note": ((before if action == ACTION_DELETE else after) or {}).get("note"),
				"reason": (after or {}).get("reason"),
				"actor_name": actor_name,
			}
			for occurred_at, action, before, after, actor_name in rows
		],
	}
