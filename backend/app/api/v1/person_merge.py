"""役割: アカウントを変えた人の情報を、今のアカウントにまとめる API（#429）"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints

from app.api.v1.roles import fetch_unmanageable_role_ids
from app.core.auth import require_admin
from app.core.errors import log_exception_without_message
from app.core.exceptions import PersonMergeError
from app.db import person_merge_repository
from app.db.audit_repository import OP_PERSON_MERGE, AuditContext, get_audit_context
from app.db.person_merge_repository import Presence
from app.services.discord_client import fetch_guild_member

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/members/merge", tags=["members"])

# 前後の空白は、貼り付けたときに入りやすいため取り除く。Discord API の URL に入れるため、数字だけを受け付ける
DiscordId = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9]{1,20}$")]


class SearchRequest(BaseModel):
	# 1 文字では、関係のない人の氏名・学生番号が多く出るため、2 文字以上にする
	query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]


class MergeTarget(BaseModel):
	old_discord_id: DiscordId
	new_discord_id: DiscordId


class MergeRequest(MergeTarget):
	plan_token: str
	# 本人をどう確認したか（登録済みの大学メールからの連絡 / 対面での学生証）
	verified_by: Literal["university_mail", "student_id_card"]


def _http_error(error: PersonMergeError) -> HTTPException:
	return HTTPException(status_code=409, detail={"code": error.code, "message": error.response_detail})


async def _fetch_presence(target: MergeTarget) -> Presence:
	"""2 つのアカウントがサーバーにいるかを、Discord で確認する（DB は次の同期まで古いことがあるため）。"""
	if target.old_discord_id == target.new_discord_id:
		raise _http_error(PersonMergeError("same_account"))
	token, guild_id = os.getenv("DISCORD_TOKEN"), os.getenv("DISCORD_GUILD_ID")
	if not token or not guild_id:
		raise HTTPException(status_code=500, detail="Discord is not configured")
	try:
		old, new = await asyncio.gather(*(
			fetch_guild_member(guild_id, discord_id, token)
			for discord_id in (target.old_discord_id, target.new_discord_id)
		))
	except Exception as e:
		log_exception_without_message(logger, "fetch guild members for merge", e)
		raise HTTPException(status_code=502, detail="Failed to check the accounts on Discord")
	return Presence(old_in_guild=old is not None, new_in_guild=new is not None)


@router.post("/search")
async def search(payload: SearchRequest, _principal: dict = Depends(require_admin)) -> dict:
	"""統合するアカウントを探す（admin のみ）。サーバーを抜けた人も含む。

	検索語に氏名や学生番号が入るため、アクセスログに残る GET のクエリではなく、本文で受け取る。
	"""
	try:
		result = await asyncio.to_thread(person_merge_repository.search_accounts, payload.query)
	except Exception as e:
		log_exception_without_message(logger, "search_accounts", e)
		raise HTTPException(status_code=500, detail="Failed to search accounts")
	return {"ok": True, **result}


@router.post("/preview")
async def preview(payload: MergeTarget, _principal: dict = Depends(require_admin)) -> dict:
	"""統合で行うことと、中止になる理由を返す（admin のみ）。何も変更しない。"""
	presence = await _fetch_presence(payload)
	try:
		result = await asyncio.to_thread(
			person_merge_repository.preview_merge, payload.old_discord_id, payload.new_discord_id, presence,
		)
	except Exception as e:
		log_exception_without_message(logger, "preview_merge", e)
		raise HTTPException(status_code=500, detail="Failed to preview the merge")
	return {"ok": True, **result}


@router.post("")
async def merge(
	payload: MergeRequest,
	principal: dict = Depends(require_admin),
	audit: AuditContext = Depends(get_audit_context),
) -> dict:
	"""前のアカウントの情報を、今のアカウントにまとめる（admin のみ）。

	Discord のロールには、次の push（POST /api/v1/roles/push）で反映する。
	"""
	# DB のトランザクションの中で Discord の応答を待たないよう、先に取得する
	presence, unmanageable_role_ids = await asyncio.gather(_fetch_presence(payload), fetch_unmanageable_role_ids())
	try:
		result = await asyncio.to_thread(
			person_merge_repository.merge_people,
			payload.old_discord_id, payload.new_discord_id, payload.plan_token, payload.verified_by, presence,
			audit.with_operation(OP_PERSON_MERGE), unmanageable_role_ids,
		)
	except PersonMergeError as e:
		raise _http_error(e)
	except Exception as e:
		log_exception_without_message(logger, "merge_people", e)
		raise HTTPException(status_code=500, detail="Failed to merge the accounts")
	logger.info("people merged: user=%s", principal.get("sub"))
	return {"ok": True, **result}
