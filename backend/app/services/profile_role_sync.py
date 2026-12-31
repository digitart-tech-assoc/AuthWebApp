"""役割: 学生プロフィールの保存と本入会で変わるロールを、Discord のメンバーに反映する（#351・#177）"""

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
	assignment_diff,
	record_discord_audit_safely,
)
from app.services.discord_client import (
	add_role_to_member,
	fetch_guild_member,
	remove_role_from_member,
	set_member_roles,
)

logger = logging.getLogger(__name__)


# 1 件でも付け外しできないロールがあると、PATCH 全体がこのステータスで失敗する。1 件ずつやり直せば、残りは反映できる
_RETRY_EACH_STATUS_CODES = frozenset({400, 403, 404})


async def apply_role_plans(
	guild_id: str,
	token: str,
	discord_id: str,
	plans: Iterable[RolePlan],
	audit: AuditContext | None,
	add_role_ids: Iterable[str] = (),
) -> None:
	"""Discord で今持っているロールと比べ、違うロールだけを付け外しする。add_role_ids は、plans とは別に付けるロール（会員ロール）。

	2 件以上の変更は、1 回の PATCH にまとめる（#177）。PATCH はロールの一覧を上書きするため、直前に取得した一覧を元にする。
	1 件だけなら、ほかのロールに触れない PUT / DELETE を使う。

	失敗しても例外は出さず、ログに残す（割当は保存済みのため、次の push で反映される）。
	付けるロールがまだ Discord にない（push 前の仮 ID）ときは、古いロールだけが外れないよう、その plan は何も変えない。
	"""
	plans = [p for p in plans if not any(role_id.startswith("draft-") for role_id in p.desired)]
	extra = set(add_role_ids)
	if not plans and len(extra) <= 2:
		# GET + PATCH にしても回数が減らないため、ほかのロールに触れない PUT で付ける
		await _apply_each(guild_id, token, discord_id, extra, set(), audit)
		return
	try:
		member = await fetch_guild_member(guild_id, discord_id, token)
	except Exception as exc:
		logger.warning("profile roles: failed to fetch the member (%s)", describe_exception(exc))
		# 今のロールが分からなくても、会員ロールは付けられる
		await _apply_each(guild_id, token, discord_id, extra, set(), audit)
		return
	if member is None:
		logger.warning("profile roles: the member is not in the guild")
		return
	current = set(member["role_ids"])
	to_add = (extra | {role_id for plan in plans for role_id in plan.desired}) - current
	to_remove = {role_id for plan in plans for role_id in plan.managed - plan.desired} & current
	if len(to_add) + len(to_remove) >= 2:
		try:
			await set_member_roles(guild_id, discord_id, sorted((current - to_remove) | to_add), token)
		except Exception as exc:
			logger.warning("profile roles: failed to set roles on Discord (%s)", describe_exception(exc))
			if getattr(exc, "status_code", None) not in _RETRY_EACH_STATUS_CODES:
				return
		else:
			await _record(audit, discord_id, to_add, to_remove)
			return
	await _apply_each(guild_id, token, discord_id, to_add, to_remove, audit)


async def _apply_each(
	guild_id: str, token: str, discord_id: str, to_add: set[str], to_remove: set[str], audit: AuditContext | None,
) -> None:
	"""ロールを 1 件ずつ付け外しする。失敗したロールはログに残し、残りを続ける。"""
	changes = [(role_id, True) for role_id in sorted(to_add)] + [(role_id, False) for role_id in sorted(to_remove)]
	for role_id, is_add in changes:
		try:
			await (add_role_to_member if is_add else remove_role_from_member)(guild_id, discord_id, role_id, token)
		except Exception as exc:
			logger.warning("profile roles: failed to change role %s on Discord (%s)", role_id, describe_exception(exc))
			continue
		await _record(audit, discord_id, {role_id} if is_add else set(), set() if is_add else {role_id})


async def _record(audit: AuditContext | None, discord_id: str, added: set[str], removed: set[str]) -> None:
	await record_discord_audit_safely(
		audit,
		[AuditLog(SYSTEM_DISCORD, TARGET_MEMBER_ROLES, discord_id, ACTION_UPDATE, None, assignment_diff(added, removed))],
	)
