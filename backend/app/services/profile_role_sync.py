"""役割: 学生プロフィールの保存で変わるロールを、Discord のメンバーに反映する（#351）"""

from __future__ import annotations

import logging
from typing import Iterable

from app.core.errors import describe_exception
from app.core.profile_roles import RolePlan
from app.db.audit_repository import (
	ACTION_UPDATE,
	SYSTEM_DISCORD,
	TARGET_MEMBER_ROLES,
	AuditContext,
	AuditLog,
	record_discord_audit_safely,
)
from app.services.discord_client import add_role_to_member, fetch_guild_member, remove_role_from_member

logger = logging.getLogger(__name__)


async def apply_role_plans(
	guild_id: str, token: str, discord_id: str, plans: Iterable[RolePlan], audit: AuditContext | None,
) -> None:
	"""Discord で今持っているロールと比べ、違うロールだけを付け外しする。

	失敗しても例外は出さず、ログに残す（割当は保存済みのため、次の push で反映される）。
	付けるロールがまだ Discord にない（push 前の仮 ID）ときは、古いロールだけが外れないよう、その plan は何も変えない。
	"""
	plans = [p for p in plans if not any(role_id.startswith("draft-") for role_id in p.desired)]
	if not plans:
		return
	try:
		member = await fetch_guild_member(guild_id, discord_id, token)
	except Exception as exc:
		logger.warning("profile roles: failed to fetch the member (%s)", describe_exception(exc))
		return
	if member is None:
		return
	current = set(member["role_ids"])
	to_add = {role_id for plan in plans for role_id in plan.desired} - current
	to_remove = {role_id for plan in plans for role_id in plan.managed - plan.desired} & current
	changes = [(role_id, True) for role_id in sorted(to_add)] + [(role_id, False) for role_id in sorted(to_remove)]
	for role_id, is_add in changes:
		try:
			await (add_role_to_member if is_add else remove_role_from_member)(guild_id, discord_id, role_id, token)
		except Exception as exc:
			logger.warning("profile roles: failed to change role %s on Discord (%s)", role_id, describe_exception(exc))
			continue
		after = {"added": [role_id] if is_add else [], "removed": [] if is_add else [role_id]}
		await record_discord_audit_safely(
			audit, [AuditLog(SYSTEM_DISCORD, TARGET_MEMBER_ROLES, discord_id, ACTION_UPDATE, None, after)],
		)
