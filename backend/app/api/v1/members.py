"""役割: メンバー管理 API"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import replace
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints

logger = logging.getLogger(__name__)

from app.core.auth import require_admin
from app.core.errors import log_exception_without_message
from app.core.exceptions import PaymentRecordError
from app.core.shared_secret import verify_internal_authorization
from app.db.audit_repository import (
	OP_ADMIN_RECONCILE,
	ACTION_UPDATE,
	OP_BOT_MEMBER_JOIN,
	OP_BOT_RECONCILE,
	OP_ADMIN_ROLE_CHANGE,
	OP_MEMBER_ADD,
	OP_PAYMENT_CANCEL,
	OP_PAYMENT_RECORD,
	OP_PRE_MEMBER_REGISTER,
	SYSTEM_DISCORD,
	TARGET_MEMBER_ROLES,
	AuditContext,
	AuditLog,
	assignment_diff,
	get_audit_context,
	internal_audit_context,
	record_audit_logs_once,
)
from app.db.repository import (
	register_pre_member,
	get_pre_member_list_with_users,
	add_to_member_list,
	register_paid_invitation,
	cancel_paid_invitation,
	get_paid_invitation_history,
    cleanup_expired_prospective_members,
    get_member_lists,
)
from app.services.admin_membership import AdminRoleConfigurationError, reconcile_admins, sync_admin_membership
from app.services.discord_client import fetch_guild_member, redact_snowflakes


router = APIRouter(prefix="/api/v1/members", tags=["members"])
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "")
DISCORD_GUILD_ID = os.getenv("DISCORD_GUILD_ID", "")


class PreMemberRequest(BaseModel):
	discord_id: str
	source: str | None = None  # 'P' = prospective, 'S' = student


class AdminSyncRequest(BaseModel):
	# Discord API の URL に入れるため、数字だけを受け付ける
	discord_id: str = Field(pattern=r"^[0-9]{1,20}$")
	# サーバーからの退出の通知か。admin の行がない人の Discord への問い合わせを省くためだけに使う
	left_guild: bool = False


Snowflake = Annotated[str, Field(pattern=r"^[0-9]{1,20}$")]


class BotRoleChange(BaseModel):
	discord_id: Snowflake
	added: list[Snowflake] = []
	removed: list[Snowflake] = []


class BotRoleAuditRequest(BaseModel):
	operation: Literal[OP_BOT_MEMBER_JOIN, OP_BOT_RECONCILE]
	# push から起動された reconcile では push の request_id、それ以外では Bot が作った UUID。同じ値の記録は 1 回だけ保存する
	request_id: str | None = Field(default=None, pattern=r"^[0-9a-f-]{36}$")
	changes: list[BotRoleChange]


class AddMemberRequest(BaseModel):
	discord_id: str
	note: str | None = None


class PaidInvitationRequest(BaseModel):
	discord_id: str
	note: str | None = None


class CancelPaidInvitationRequest(BaseModel):
	discord_id: str
	reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


@router.post("/pre_member/register")
async def register_pre_member_endpoint(
	payload: PreMemberRequest,
	authorization: str | None = Header(default=None),
) -> dict:
	"""Discord bot から新しい参加者を pre_member_list に登録する内部エンドポイント。
	
	認証: SHARED_SECRET によるベアラートークン認証
	"""
	verify_internal_authorization(authorization)
	
	try:
		# SHARED_SECRET で認証する内部呼び出しのため、操作した人は internal-service とする
		audit = internal_audit_context(OP_PRE_MEMBER_REGISTER)
		result = await asyncio.to_thread(register_pre_member, payload.discord_id, payload.source, audit)
		return {"ok": True, "discord_id": payload.discord_id, "result": result}
	except Exception as e:
		log_exception_without_message(logger, "register_pre_member", e)
		raise HTTPException(status_code=400, detail="Failed to register pre-member")


@router.get("/internal/lists")
async def internal_get_lists(authorization: str | None = Header(default=None)) -> dict:
	"""内部用: member_list/admin_list/pre_member_list を取得（Discord ボット専用）。

	認証: SHARED_SECRET によるベアラートークン
	"""
	verify_internal_authorization(authorization)

	try:
		result = await asyncio.to_thread(get_member_lists)
		return {"ok": True, "data": result}
	except Exception as e:
		log_exception_without_message(logger, "internal_get_lists", e)
		raise HTTPException(status_code=500, detail="Failed to fetch member lists")


@router.post("/internal/admin/sync")
async def internal_sync_admin(
	payload: AdminSyncRequest,
	authorization: str | None = Header(default=None),
) -> dict:
	"""内部用: 1 人分の admin の行を Discord の状態に合わせる（Discord ボット専用。#252）。

	admin ロールの有無は Discord API で取り直して判定する。失敗したときは行を変更しない。
	認証: SHARED_SECRET によるベアラートークン
	"""
	verify_internal_authorization(authorization)
	if not DISCORD_TOKEN or not DISCORD_GUILD_ID:
		raise HTTPException(status_code=500, detail="DISCORD_TOKEN or DISCORD_GUILD_ID is not configured")

	try:
		result = await sync_admin_membership(
			DISCORD_GUILD_ID, DISCORD_TOKEN, payload.discord_id, internal_audit_context(OP_ADMIN_ROLE_CHANGE),
			left_guild=payload.left_guild,
		)
		return {"ok": True, "discord_id": payload.discord_id, **result}
	except AdminRoleConfigurationError as e:
		logger.error("internal_sync_admin: %s", e)
		raise HTTPException(status_code=400, detail="Admin role IDs are not configured correctly")
	except Exception as e:
		log_exception_without_message(logger, "internal_sync_admin", e)
		raise HTTPException(status_code=502, detail="Failed to sync admin membership")


@router.post("/internal/admin/reconcile")
async def internal_reconcile_admins(authorization: str | None = Header(default=None)) -> dict:
	"""内部用: 全員分の admin の行を Discord の状態に合わせる（Discord ボット専用。#404）。

	Bot が起動時と定期的に呼ぶ。Discord から取得できなかったときは行を変更しない。
	認証: SHARED_SECRET によるベアラートークン
	"""
	verify_internal_authorization(authorization)
	if not DISCORD_TOKEN or not DISCORD_GUILD_ID:
		raise HTTPException(status_code=500, detail="DISCORD_TOKEN or DISCORD_GUILD_ID is not configured")

	try:
		result = await reconcile_admins(DISCORD_GUILD_ID, DISCORD_TOKEN, internal_audit_context(OP_ADMIN_RECONCILE))
		return {"ok": True, **result}
	except Exception as e:
		log_exception_without_message(logger, "internal_reconcile_admins", e)
		raise HTTPException(status_code=502, detail="Failed to reconcile admin memberships")


@router.post("/internal/role-audit-logs")
async def internal_record_role_changes(
	payload: BotRoleAuditRequest,
	authorization: str | None = Header(default=None),
) -> dict:
	"""内部用: Bot が Discord で付け外ししたロールを監査ログに記録する（Discord ボット専用。#229）。

	認証: SHARED_SECRET によるベアラートークン
	"""
	verify_internal_authorization(authorization)
	audit = internal_audit_context(payload.operation)
	if payload.request_id:
		audit = replace(audit, request_id=payload.request_id)
	logs = [
		AuditLog(SYSTEM_DISCORD, TARGET_MEMBER_ROLES, change.discord_id, ACTION_UPDATE, None, diff)
		for change in payload.changes
		if (diff := assignment_diff(change.added, change.removed))
	]
	try:
		recorded = await asyncio.to_thread(record_audit_logs_once, audit, logs)
	except Exception as e:
		log_exception_without_message(logger, "internal_record_role_changes", e)
		raise HTTPException(status_code=500, detail="Failed to record role changes")
	return {"ok": True, "recorded": recorded}


@router.post("/pre_member/cleanup")
async def cleanup_pre_members_endpoint(
	authorization: str | None = Header(default=None),
) -> dict:
	"""Trigger cleanup of expired prospective pre-members.

	Intended to be called by the discord-bot (internal), protected by SHARED_SECRET.
	"""
	verify_internal_authorization(authorization)

	try:
		result = await asyncio.to_thread(cleanup_expired_prospective_members)
		return {"ok": True, "data": result}
	except Exception as e:
		log_exception_without_message(logger, "cleanup_expired_prospective_members", e)
		raise HTTPException(status_code=500, detail="Failed to clean up pre-members")


@router.get("/pre_member/list")
async def get_pre_member_list(
	search: str | None = Query(None),
	include_joined: bool = Query(False),
	_principal: dict = Depends(require_admin),
) -> dict:
	"""Pre-member一覧を取得（admin のみ）。
	
	クエリパラメータ:
	- search: discord_id で検索
	- include_joined: 今年度に本入会を終えた人も含める

	Discord APIからユーザー名を取得して附属させる。
	"""
	try:
		result = await asyncio.to_thread(get_pre_member_list_with_users, search, include_joined)
		
		# Discord API から各ユーザーの username を取得（セマフォで並列化 + リトライ付き）
		if DISCORD_TOKEN and DISCORD_GUILD_ID:
			concurrency = 5
			max_retries = 2
			sem = asyncio.Semaphore(concurrency)

			async def _fetch_with_sem(member):
				async with sem:
					for attempt in range(max_retries + 1):
						try:
							# 一覧の人数分、同じバケットへ続けて送るので、残りが 0 ならリセットまで待つ
							result_member = await fetch_guild_member(
								DISCORD_GUILD_ID,
								member["discord_id"],
								DISCORD_TOKEN,
								wait_for_bucket_reset=True,
							)
							if result_member is None:
								if attempt < max_retries:
									await asyncio.sleep(0.5 * (attempt + 1))
									continue
								else:
									return None
							return result_member
						except Exception as e:
							if attempt < max_retries:
								logger.warning("[RETRY %d] Failed to fetch Discord user: %s", attempt + 1, redact_snowflakes(e))
								await asyncio.sleep(0.5 * (attempt + 1))
							else:
								logger.error("[FAILED] Fetch Discord user failed after %d attempts: %s", max_retries + 1, redact_snowflakes(e))
								return None
					return None

			tasks = [_fetch_with_sem(member) for member in result]
			discord_members = await asyncio.gather(*tasks)
			for member, discord_member in zip(result, discord_members):
				if discord_member and isinstance(discord_member, dict):
					# サーバー表示名を優先、なければグローバルユーザー名を使用
					member["discord_username"] = discord_member.get("display_name") or discord_member.get("username") or "(unknown)"
					member["discord_display_name"] = discord_member.get("display_name")
				else:
					member["discord_username"] = "(ユーザー情報取得失敗)"
					member["discord_display_name"] = None
		else:
			for member in result:
				member["discord_username"] = "(token not configured)"
				member["discord_display_name"] = None
		
		return {"ok": True, "data": result}
	except Exception as e:
		log_exception_without_message(logger, "get_pre_member_list", e)
		raise HTTPException(status_code=400, detail="Failed to fetch pre-member list")


@router.post("/member/add")
async def add_member(
	payload: AddMemberRequest,
	_principal: dict = Depends(require_admin),
	audit: AuditContext = Depends(get_audit_context),
) -> dict:
	"""Pre-member を member_list に追加（admin のみ）。
	
	同時に paid_invitations にも登録する場合必要があれば。
	ロールの割当（member ロールの追加・pre-member ロールの削除）も同じトランザクションで変える（#251）。
	"""
	try:
		assigned_by = _principal.get("discord_id") or _principal.get("sub", "unknown")
		result = await asyncio.to_thread(
			add_to_member_list,
			payload.discord_id,
			assigned_by,
			payload.note,
			audit.with_operation(OP_MEMBER_ADD),
		)
		return {"ok": True, "data": result}
	except ValueError as e:
		log_exception_without_message(logger, "add_to_member_list", e, level=logging.WARNING)
		raise HTTPException(status_code=400, detail="Failed to add member")
	except Exception as e:
		log_exception_without_message(logger, "add_to_member_list", e)
		raise HTTPException(status_code=500, detail="Failed to add member")


_PAYMENT_ERROR_STATUS = {"not_recorded": 404, "not_recorder": 403}


def _payment_error(error: PaymentRecordError) -> HTTPException:
	return HTTPException(
		status_code=_PAYMENT_ERROR_STATUS.get(error.code, 409),
		detail={"code": error.code, "message": error.response_detail},
	)


def _actor_ids(principal: dict) -> set[str]:
	"""paid_invitations.assigned_by に入りうる、操作する admin の ID"""
	return {str(value) for value in (principal.get("discord_id"), principal.get("sub")) if value}


@router.post("/paid_invitation/register")
async def register_paid_invitation_endpoint(
	payload: PaidInvitationRequest,
	_principal: dict = Depends(require_admin),
	audit: AuditContext = Depends(get_audit_context),
) -> dict:
	"""入会費の支払いを paid_invitations に記録する（admin のみ）。すでに記録がある人は 409"""
	try:
		assigned_by = _principal.get("discord_id") or _principal.get("sub") or "unknown"

		# principal（JWT のクレーム）にはメールアドレス等が含まれるため、内部 ID だけを出す
		logger.info("register_paid_invitation: user=%s", _principal.get("sub"))

		result = await asyncio.to_thread(
			register_paid_invitation,
			payload.discord_id,
			payload.note,
			assigned_by,
			audit.with_operation(OP_PAYMENT_RECORD),
		)
		return {"ok": True, "data": result}
	except PaymentRecordError as e:
		raise _payment_error(e)
	except Exception as e:
		log_exception_without_message(logger, "register_paid_invitation", e)
		raise HTTPException(status_code=400, detail="Failed to register paid invitation")


@router.post("/paid_invitation/cancel")
async def cancel_paid_invitation_endpoint(
	payload: CancelPaidInvitationRequest,
	_principal: dict = Depends(require_admin),
	audit: AuditContext = Depends(get_audit_context),
) -> dict:
	"""入会費の支払い記録を取り消す（記録した admin 本人のみ。#349）"""
	try:
		await asyncio.to_thread(
			cancel_paid_invitation,
			payload.discord_id,
			payload.reason,
			_actor_ids(_principal),
			audit.with_operation(OP_PAYMENT_CANCEL),
		)
		return {"ok": True}
	except PaymentRecordError as e:
		raise _payment_error(e)
	except Exception as e:
		log_exception_without_message(logger, "cancel_paid_invitation", e)
		raise HTTPException(status_code=500, detail="Failed to cancel paid invitation")


@router.get("/paid_invitation/{discord_id}/history")
async def get_paid_invitation_history_endpoint(discord_id: str, _principal: dict = Depends(require_admin)) -> dict:
	"""入会費の支払いの記録と取り消しの履歴を取得する（admin のみ。#349）"""
	try:
		result = await asyncio.to_thread(get_paid_invitation_history, discord_id, _actor_ids(_principal))
		return {"ok": True, "data": result}
	except Exception as e:
		log_exception_without_message(logger, "get_paid_invitation_history", e)
		raise HTTPException(status_code=500, detail="Failed to fetch payment history")

