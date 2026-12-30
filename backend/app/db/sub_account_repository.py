"""役割: サブアカウントの招待リンクと、本アカウントとの対応に関する永続化処理（#339）"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.config import SUB_ACCOUNT_INVITE_EXPIRY_MINUTES, SUB_ACCOUNT_LIMIT, MembershipType
from app.core.exceptions import SubAccountError
from app.db.connection import _connect, retry_on_deadlock
from app.db.membership_assignment_repository import lock_memberships


def _membership_types(cur: Any, discord_id: str) -> set[str]:
	cur.execute("SELECT membership_type FROM user_memberships WHERE discord_id = %s", (discord_id,))
	return {row[0] for row in cur.fetchall()}


def is_eligible_owner(types: set[str]) -> bool:
	"""サブアカウントを招待できる種別か（member か OB/OG で、サブアカウントではない）。"""
	return MembershipType.SUB_USER not in types and bool(types & {MembershipType.MEMBER, MembershipType.OBOG})


def fetch_membership_types(discord_id: str) -> set[str]:
	with _connect() as conn:
		with conn.cursor() as cur:
			return _membership_types(cur, discord_id)


def _ensure_can_invite(cur: Any, issuer_discord_id: str) -> None:
	"""招待できる種別か、上限に達していないかを確認する。"""
	if not is_eligible_owner(_membership_types(cur, issuer_discord_id)):
		raise SubAccountError(SubAccountError.ISSUER_NOT_ELIGIBLE)
	cur.execute(
		"SELECT discord_id FROM user_memberships WHERE owner_discord_id = %s ORDER BY discord_id", (issuer_discord_id,)
	)
	if len(cur.fetchall()) >= SUB_ACCOUNT_LIMIT:
		raise SubAccountError(SubAccountError.LIMIT_REACHED)


@retry_on_deadlock
def create_invite(issuer_discord_id: str, token_hash: str) -> datetime:
	"""招待を保存し、有効期限を返す。発行できなければ SubAccountError を送出する。

	同じ人が前に発行した未使用の招待は消す（有効なリンクを 1 人 1 つにする）。
	"""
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
