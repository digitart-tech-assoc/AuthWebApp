"""役割: サブアカウントの招待リンクと、本アカウントとの対応に関する永続化処理（#339）"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.config import SUB_ACCOUNT_INVITE_EXPIRY_MINUTES, SUB_ACCOUNT_LIMIT, MembershipType
from app.core.exceptions import SubAccountError
from app.core.membership_roles import membership_role_ids, missing_membership_role_id_env_vars
from app.db.audit_repository import AuditContext, insert_audit_logs
from app.db.connection import _connect, retry_on_deadlock
from app.db.guild_repository import member_roles_audit_logs
from app.db.membership_assignment_repository import (
	fetch_membership_types_in_tx,
	fetch_sub_account_ids,
	has_member_records,
	is_eligible_owner,
	lock_memberships,
	membership_audit_logs,
)
from app.db.membership_history import SOURCE_SUB_ACCOUNT
from app.db.people_repository import sync_people

logger = logging.getLogger(__name__)


def _ensure_configured() -> None:
	"""sub垢 のロール ID が設定されているかを確認する。未設定のまま登録すると、付けるロールがないまま成功するため（#419）。"""
	missing = missing_membership_role_id_env_vars((MembershipType.SUB_USER,))
	if missing:
		logger.warning("Rejected a sub account request because membership role IDs are not set: %s", ", ".join(missing))
		raise SubAccountError(SubAccountError.NOT_CONFIGURED)


def fetch_membership_types(discord_id: str) -> set[str]:
	with _connect() as conn:
		with conn.cursor() as cur:
			return fetch_membership_types_in_tx(cur, discord_id)


def _ensure_can_invite(cur: Any, issuer_discord_id: str) -> None:
	"""招待できる種別か、上限に達していないかを確認する。"""
	if not is_eligible_owner(fetch_membership_types_in_tx(cur, issuer_discord_id)):
		raise SubAccountError(SubAccountError.ISSUER_NOT_ELIGIBLE)
	if len(fetch_sub_account_ids(cur, issuer_discord_id)) >= SUB_ACCOUNT_LIMIT:
		raise SubAccountError(SubAccountError.LIMIT_REACHED)


@retry_on_deadlock
def create_invite(issuer_discord_id: str, token_hash: str) -> datetime:
	"""招待を保存し、有効期限を返す。発行できなければ SubAccountError を送出する。

	同じ人が前に発行した未使用の招待は消す（有効なリンクを 1 人 1 つにする）。
	"""
	_ensure_configured()
	expires_at = datetime.now(timezone.utc) + timedelta(minutes=SUB_ACCOUNT_INVITE_EXPIRY_MINUTES)
	with _connect() as conn:
		with conn.cursor() as cur:
			lock_memberships(cur)
			_ensure_can_invite(cur, issuer_discord_id)
			cur.execute(
				"DELETE FROM sub_account_invites WHERE issuer_discord_id = %s AND used_at IS NULL", (issuer_discord_id,)
			)
			cur.execute(
				"INSERT INTO sub_account_invites (token_hash, issuer_discord_id, expires_at) VALUES (%s, %s, %s)",
				(token_hash, issuer_discord_id, expires_at),
			)
		conn.commit()
	return expires_at


def fetch_sub_accounts(owner_discord_id: str) -> list[dict[str, Any]]:
	"""本アカウントに紐づくサブアカウントを、登録した順に返す。

	名前とアイコンは guild_members（「Discord から同期」で更新）の値で、なければ None になる。
	"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				SELECT m.discord_id, m.assigned_at, g.username, g.display_name, g.avatar
				FROM user_memberships AS m
				LEFT JOIN guild_members AS g ON g.user_id = m.discord_id
				WHERE m.owner_discord_id = %s
				ORDER BY m.assigned_at, m.discord_id
				""",
				(owner_discord_id,),
			)
			return [
				{
					"discord_id": row[0],
					"registered_at": row[1].isoformat() if row[1] else None,
					"username": row[2],
					"display_name": row[3],
					"avatar": row[4],
				}
				for row in cur.fetchall()
			]


def _check_invite(cur: Any, token_hash: str, discord_id: str, *, lock: bool) -> dict[str, Any]:
	"""招待で登録できるかを確認し、発行者・期限・登録済みかを返す。登録できなければ SubAccountError を送出する。

	同じ人がすでにこの招待で登録していれば、使用済み・期限切れでも registered を True にして返す
	（通信の失敗などで確定をやり直しても、結果を受け取れるようにするため）。
	"""
	cur.execute(
		"SELECT issuer_discord_id, expires_at, used_at, used_by_discord_id FROM sub_account_invites WHERE token_hash = %s"
		+ (" FOR UPDATE" if lock else ""),
		(token_hash,),
	)
	row = cur.fetchone()
	if row is None:
		raise SubAccountError(SubAccountError.INVITE_NOT_FOUND)
	issuer, expires_at, used_at, used_by = row
	invite = {"issuer_discord_id": issuer, "expires_at": expires_at, "registered": False}
	if used_at is not None:
		if used_by == discord_id and discord_id in fetch_sub_account_ids(cur, issuer):
			return {**invite, "registered": True}
		raise SubAccountError(SubAccountError.INVITE_USED)
	if expires_at <= datetime.now(timezone.utc):
		raise SubAccountError(SubAccountError.INVITE_EXPIRED)
	if discord_id == issuer:
		raise SubAccountError(SubAccountError.SELF_INVITE)
	types = fetch_membership_types_in_tx(cur, discord_id)
	if types & {MembershipType.MEMBER, MembershipType.OBOG, MembershipType.ADMIN}:
		raise SubAccountError(SubAccountError.ALREADY_MEMBER)
	if MembershipType.SUB_USER in types:
		raise SubAccountError(SubAccountError.ALREADY_SUB_ACCOUNT)
	if has_member_records(cur, discord_id):
		raise SubAccountError(SubAccountError.HAS_MEMBER_RECORDS)
	_ensure_can_invite(cur, issuer)
	return invite


def preview_invite(token_hash: str, discord_id: str) -> dict[str, Any]:
	"""確認画面に出す情報（発行者と期限）を返す。何も変更しない。"""
	_ensure_configured()
	with _connect() as conn:
		with conn.cursor() as cur:
			invite = _check_invite(cur, token_hash, discord_id, lock=False)
			cur.execute(
				"SELECT username, display_name, avatar FROM guild_members WHERE user_id = %s", (invite["issuer_discord_id"],)
			)
			username, display_name, avatar = cur.fetchone() or (None, None, None)
	return {**invite, "username": username, "display_name": display_name, "avatar": avatar}


@retry_on_deadlock
def register_sub_account(token_hash: str, discord_id: str, audit: AuditContext | None = None) -> None:
	"""招待を使い、サブアカウントとして登録する。登録できなければ SubAccountError を送出する。

	1 つのトランザクションで、sub_user の行（本アカウントとの対応つき）と sub垢 の割当を追加し、
	pre_member の行と割当を外し、招待を使用済みにする。Discord への反映は呼び出し元で行う。
	"""
	_ensure_configured()
	configured = membership_role_ids()
	with _connect() as conn:
		with conn.cursor() as cur:
			lock_memberships(cur)
			invite = _check_invite(cur, token_hash, discord_id, lock=True)
			if invite["registered"]:
				return
			owner = invite["issuer_discord_id"]
			cur.execute(
				"""
				INSERT INTO user_memberships (discord_id, membership_type, assigned_by, owner_discord_id, assigned_at, created_at)
				VALUES (%s, 'sub_user', %s, %s, now(), now())
				""",
				(discord_id, owner, owner),
			)
			cur.execute(
				"DELETE FROM user_memberships WHERE discord_id = %s AND membership_type = 'pre_member'", (discord_id,)
			)
			removed_types = [MembershipType.PRE_MEMBER] if cur.rowcount > 0 else []

			added_role_ids: list[str] = []
			for role_id in configured[MembershipType.SUB_USER]:
				cur.execute(
					"INSERT INTO role_member_assignments (role_id, user_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
					(role_id, discord_id),
				)
				if cur.rowcount > 0:
					added_role_ids.append(role_id)
			removed_role_ids: list[str] = []
			for role_id in configured[MembershipType.PRE_MEMBER]:
				cur.execute(
					"DELETE FROM role_member_assignments WHERE role_id = %s AND user_id = %s", (role_id, discord_id)
				)
				if cur.rowcount > 0:
					removed_role_ids.append(role_id)

			cur.execute(
				"UPDATE sub_account_invites SET used_at = now(), used_by_discord_id = %s WHERE token_hash = %s",
				(discord_id, token_hash),
			)
			insert_audit_logs(cur, audit, [
				*membership_audit_logs(discord_id, [MembershipType.SUB_USER], removed_types, added_owner=owner),
				*member_roles_audit_logs(discord_id, added_role_ids, removed_role_ids),
			])
			sync_people(cur, [discord_id], source=SOURCE_SUB_ACCOUNT)
		conn.commit()
