"""役割: 登録したサブアカウントの Discord への反映（#345）"""

from __future__ import annotations

import logging
import os
from typing import Any

from app.core.config import MembershipType
from app.core.errors import describe_exception
from app.core.membership_roles import membership_role_ids
from app.db.audit_repository import (
	ACTION_UPDATE,
	SYSTEM_DISCORD,
	TARGET_MEMBER_ROLES,
	AuditContext,
	AuditLog,
	record_discord_audit_safely,
)
from app.services.discord_client import (
	add_role_to_member,
	create_single_use_invite_url,
	fetch_guild_member,
	remove_role_from_member,
)

logger = logging.getLogger(__name__)


async def sync_registered_sub_account(discord_id: str, audit: AuditContext) -> dict[str, Any]:
	"""サーバーにいれば sub垢 ロールを付けて pre-member ロールを外し、いなければ 1 回限りの招待 URL を作る。

	失敗しても登録は取り消さない。ロールは次の push か、サーバーへの参加時に Bot が付ける。
	"""
	result: dict[str, Any] = {"in_server": None, "roles_synced": False, "discord_invite_url": None}
	token, guild_id = os.getenv("DISCORD_TOKEN"), os.getenv("DISCORD_GUILD_ID")
	if not token or not guild_id:
		return result
	try:
		member = await fetch_guild_member(guild_id, discord_id, token)
	except Exception as exc:
		logger.warning("Failed to check whether a sub account is in the server (%s)", describe_exception(exc))
		return result
	if member is None:
		return {**result, "in_server": False, "discord_invite_url": await create_single_use_invite_url(token)}

	current = set(member["role_ids"])
	configured = membership_role_ids()
	changes = [
		*((add_role_to_member, "added", r) for r in configured[MembershipType.SUB_USER] if r not in current),
		*((remove_role_from_member, "removed", r) for r in configured[MembershipType.PRE_MEMBER] if r in current),
	]
	done: dict[str, list[str]] = {"added": [], "removed": []}
	for apply, key, role_id in changes:
		try:
			await apply(guild_id, discord_id, role_id, token)
			done[key].append(role_id)
		except Exception as exc:
			logger.warning("Failed to update role %s of a sub account (%s)", role_id, describe_exception(exc))
	if done["added"] or done["removed"]:
		await record_discord_audit_safely(audit, [
			AuditLog(SYSTEM_DISCORD, TARGET_MEMBER_ROLES, discord_id, ACTION_UPDATE, None, done),
		])
	return {**result, "in_server": True, "roles_synced": len(done["added"]) + len(done["removed"]) == len(changes)}
