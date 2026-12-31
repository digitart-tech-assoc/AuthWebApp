"""役割: マニフェストAPI"""

from __future__ import annotations

import asyncio
from collections.abc import Collection

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.roles import fetch_bot_role_control, fetch_protected_role_ids
from app.core.auth import require_admin, require_member
from app.core.config import DISCORD_GUILD_ROLE_LIMIT
from app.core.exceptions import (
	MembershipAssignmentError,
	ProtectedRoleAssignmentError,
	RoleAssignmentChangeConflictError,
	RoleLimitExceededError,
)
from app.core.membership_roles import membership_role_ids
from app.db.audit_repository import OP_MANIFEST_PATCH, OP_MANIFEST_PUT, AuditContext, get_audit_context
from app.db.repository import fetch_manifest, patch_manifest_db, replace_manifest, validate_role_assignment_changes


router = APIRouter(prefix="/api/v1", tags=["manifest"])


class Category(BaseModel):
	id: str
	name: str
	display_order: int = 0
	is_collapsed: bool = False
	permissions: int = 0
	is_restricted: bool = False


class Role(BaseModel):
	role_id: str
	name: str
	color: str = "#000000"
	hoist: bool = False
	mentionable: bool = False
	permissions: int = 0
	position: int
	category_id: str | None = None
	is_our_bot: bool = False
	# 会員種別のロールなら種別名（GET でだけ返す。保存では使わない。#251）
	membership_type: str | None = None
	# Bot が操作できるロールか（GET でだけ返す。保存では使わない。#213）
	bot_manageable: bool = False
	# Bot が並び替えられるロールか（GET でだけ返す。Bot より下の managed ロールは、編集できなくても true になる）
	bot_movable: bool = False
	# Bot の最上位ロール以上のロールか（GET でだけ返す。保存では使わない。push で Discord に合わせて更新する。#327）
	is_locked: bool = False


class Manifest(BaseModel):
	categories: list[Category] = Field(default_factory=list)
	roles: list[Role] = Field(default_factory=list)
	role_assignments: dict[str, list[str]] = Field(default_factory=dict)
	# Bot の実効権限（GET でだけ返す）。Bot の操作可能範囲を特定できなければ None（#213）
	bot_permissions: int | None = None


class ManifestPut(Manifest):
	"""PUT で受け取るマニフェスト。"""

	# sub垢 を新しく付ける人の Discord ID -> 持ち主の Discord ID（#364）
	sub_account_owners: dict[str, str] = Field(default_factory=dict)


class RoleAssignmentChange(BaseModel):
	"""1 ロール分の割当の差分（#228）。送ったメンバーだけを追加・削除し、それ以外のメンバーには触れない。"""

	model_config = ConfigDict(extra="forbid")

	added: list[str] = Field(default_factory=list)
	removed: list[str] = Field(default_factory=list)


class ManifestPatch(BaseModel):
	# 廃止した upsert_role_assignments（全員分を送る形式）を送る古い画面が、割当を保存せずに成功しないよう、
	# 知らない項目は 422 にする（#228）
	model_config = ConfigDict(extra="forbid")

	upsert_categories: list[Category] = Field(default_factory=list)
	delete_category_ids: list[str] = Field(default_factory=list)
	upsert_roles: list[Role] = Field(default_factory=list)
	delete_role_ids: list[str] = Field(default_factory=list)
	role_assignment_changes: dict[str, RoleAssignmentChange] = Field(default_factory=dict)
	# sub垢 を新しく付ける人の Discord ID -> 持ち主の Discord ID（#364）
	sub_account_owners: dict[str, str] = Field(default_factory=dict)


def _role_membership_types() -> dict[str, str]:
	"""ロール ID -> 会員種別（環境変数で設定した種別のロールだけ）。"""
	return {role_id: m_type for m_type, ids in membership_role_ids().items() for role_id in ids}


# 保存の失敗の種類。画面は detail.code で文言を出し分ける（同じステータスを返す認可エラーなどと区別するため）
ERROR_MEMBERSHIP_ASSIGNMENT_INVALID = "membership_assignment_invalid"
ERROR_PROTECTED_ROLE_ASSIGNMENT = "protected_role_assignment"
ERROR_DISCORD_UNAVAILABLE = "discord_unavailable"
ERROR_ASSIGNMENT_CHANGE_CONFLICT = "assignment_change_conflict"


def _error(status_code: int, code: str, message: str, **cause: object) -> HTTPException:
	"""cause には、原因の Discord ID・ロール ID・種別名・上限の値だけを渡す（画面が名前を引いて表示する。#263）。

	氏名・ユーザー名などの個人情報は渡さない（docs/logging-and-errors.md §3.2）。
	"""
	return HTTPException(status_code=status_code, detail={"code": code, "message": message, **cause})


async def _protected_role_ids_for(role_ids: Collection[str]) -> frozenset[str]:
	"""割当を保存するロールがあるときだけ、Discord で直接付け外しするロールを Discord から取得する。"""
	if not role_ids:
		return frozenset()
	try:
		return await fetch_protected_role_ids()
	except HTTPException as exc:
		if exc.status_code != 502:
			raise
		# detail は roles API の固定文言（_unwrap_discord_fetch）
		raise _error(502, ERROR_DISCORD_UNAVAILABLE, exc.detail) from exc


def _assignment_change_conflict_error(exc: RoleAssignmentChangeConflictError) -> HTTPException:
	# 固定文言にロール ID と Discord ID だけを埋めたもの（app/core/exceptions.py）
	return _error(
		400, ERROR_ASSIGNMENT_CHANGE_CONFLICT, exc.response_detail,
		role_id=exc.role_id, discord_id=exc.discord_id,
	)


def _role_limit_error(exc: RoleLimitExceededError) -> HTTPException:
	# 固定文言に上限の値だけを埋めたもの（app/core/exceptions.py）
	return _error(400, RoleLimitExceededError.CODE, exc.response_detail, limit=exc.limit)


async def _save(
	func, *args, protected_role_ids: frozenset[str], sub_account_owners: dict[str, str],
) -> None:
	"""保存を実行し、割当・ロール数の検証エラーを HTTP エラーにする（#251, #228, #235）。"""
	try:
		await asyncio.to_thread(
			func, *args, protected_role_ids=protected_role_ids, sub_account_owners=sub_account_owners,
		)
	except RoleLimitExceededError as exc:
		raise _role_limit_error(exc) from exc
	except RoleAssignmentChangeConflictError as exc:
		# 通常は patch_manifest で先に検証して 400 を返すが、リポジトリ側で検出した場合も 500 にしない
		raise _assignment_change_conflict_error(exc) from exc
	except ProtectedRoleAssignmentError as exc:
		# 固定文言にロール ID だけを埋めたもの（app/core/exceptions.py）
		raise _error(403, ERROR_PROTECTED_ROLE_ASSIGNMENT, exc.response_detail, role_id=exc.role_id) from exc
	except MembershipAssignmentError as exc:
		# 固定文言に Discord ID と種別名だけを埋めたもの（app/core/exceptions.py）
		raise _error(
			400, ERROR_MEMBERSHIP_ASSIGNMENT_INVALID, exc.response_detail,
			discord_id=exc.discord_id, membership_types=list(exc.membership_types), reason=exc.reason,
		) from exc


@router.get("/manifest", response_model=Manifest)
async def get_manifest(_principal: dict = Depends(require_member)) -> Manifest:
	"""マニフェスト取得。member / sub_user / obog / admin のみ許可。"""
	data, bot_control = await asyncio.gather(asyncio.to_thread(fetch_manifest), fetch_bot_role_control())
	# 特定できないときは、すべて操作できないものとして返す（push・self-batch の判定と同じ）
	role_types = _role_membership_types()
	for role in data.get("roles", []):
		role["membership_type"] = role_types.get(role["role_id"])
		role["bot_manageable"] = bot_control is not None and role["role_id"] not in bot_control.unmanageable
		role["bot_movable"] = bot_control is not None and role["role_id"] not in bot_control.immovable
	return Manifest(**data, bot_permissions=bot_control.permissions if bot_control is not None else None)


@router.put("/manifest", response_model=Manifest)
async def put_manifest(
	payload: ManifestPut,
	_principal: dict = Depends(require_admin),
	audit: AuditContext = Depends(get_audit_context),
) -> Manifest:
	"""マニフェスト保存。admin のみ許可。

	会員種別のロールの割当を変えると、user_memberships も更新する。種別として成り立たない割当は 400 を返す。
	sub垢 を新しく付ける人は、sub_account_owners で持ち主を指定する。なければ 400 を返す（#364）。
	Discord で直接付け外しするロールの割当を変えようとした場合は 403 を返す（#251）。
	ロール数が DISCORD_GUILD_ROLE_LIMIT を超える場合は、保存せずに 400 を返す（#235）。
	"""
	# Discord に問い合わせる前に拒否する（replace_manifest でも同じ確認をする）
	if len({r.role_id for r in payload.roles}) > DISCORD_GUILD_ROLE_LIMIT:
		raise _role_limit_error(RoleLimitExceededError(DISCORD_GUILD_ROLE_LIMIT))
	await _save(
		replace_manifest,
		[c.model_dump() for c in payload.categories],
		[r.model_dump() for r in payload.roles],
		payload.role_assignments,
		audit.with_operation(OP_MANIFEST_PUT),
		protected_role_ids=await _protected_role_ids_for(payload.role_assignments.keys()),
		sub_account_owners=payload.sub_account_owners,
	)
	return payload


@router.patch("/manifest")
async def patch_manifest(
	payload: ManifestPatch,
	_principal: dict = Depends(require_admin),
	audit: AuditContext = Depends(get_audit_context),
) -> dict:
	"""マニフェスト差分保存。admin のみ許可。

	会員種別のロールの割当を変えると、user_memberships も更新する。種別として成り立たない割当は 400 を返す。
	sub垢 を新しく付ける人は、sub_account_owners で持ち主を指定する。なければ 400 を返す（#364）。
	Discord で直接付け外しするロールの割当を変えようとした場合は 403 を返す（#251）。

	割当は role_assignment_changes で送ったメンバーだけを追加・削除する（#228）。
	同じメンバーを同じロールの added と removed の両方に指定した場合は、Discord に問い合わせずに 400 を返す。
	ロールを追加して、保存後のロール数が DISCORD_GUILD_ROLE_LIMIT を超える場合は、保存せずに 400 を返す（#235）。
	"""
	changes = {role_id: change.model_dump() for role_id, change in payload.role_assignment_changes.items()}
	try:
		validate_role_assignment_changes(changes)
	except RoleAssignmentChangeConflictError as exc:
		raise _assignment_change_conflict_error(exc) from exc
	# added / removed がどちらも空のロールは何も変えないため、Discord への問い合わせの要否に含めない
	changed_role_ids = [role_id for role_id, c in changes.items() if c["added"] or c["removed"]]
	await _save(
		patch_manifest_db,
		[c.model_dump() for c in payload.upsert_categories],
		payload.delete_category_ids,
		[r.model_dump() for r in payload.upsert_roles],
		payload.delete_role_ids,
		changes,
		audit.with_operation(OP_MANIFEST_PATCH),
		protected_role_ids=await _protected_role_ids_for(changed_role_ids),
		sub_account_owners=payload.sub_account_owners,
	)
	return {"ok": True}
