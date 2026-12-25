"""役割: サブアカウントの招待リンクの発行と、紐づくサブアカウントの取得（#339）"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import get_current_principal, require_member
from app.core.config import (
	SUB_ACCOUNT_INVITE_RATE_LIMIT,
	SUB_ACCOUNT_INVITE_RATE_WINDOW_SECONDS,
	SUB_ACCOUNT_LIMIT,
)
from app.core.errors import describe_exception
from app.core.exceptions import SubAccountError
from app.core.rate_limit import SlidingWindowRateLimiter, enforce_rate_limit
from app.db import sub_account_repository
from app.services.discord_client import fetch_guild_member

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/sub-accounts", tags=["sub-accounts"])

_invite_limiter = SlidingWindowRateLimiter(SUB_ACCOUNT_INVITE_RATE_LIMIT, SUB_ACCOUNT_INVITE_RATE_WINDOW_SECONDS)


def _hash_token(token: str) -> str:
	# トークンは 256 ビットの乱数で総当たりできないため、OTP と違い、検索できる SHA-256 で足りる
	return hashlib.sha256(token.encode()).hexdigest()


def _http_error(error: SubAccountError) -> HTTPException:
	return HTTPException(status_code=error.status_code, detail={"code": error.code, "message": error.response_detail})


def _require_discord_id(principal: dict = Depends(get_current_principal)) -> str:
	discord_id = principal.get("discord_id")
	if not discord_id:
		raise HTTPException(status_code=401, detail="Discord account not linked")
	return discord_id


async def _with_discord_profile(account: dict[str, Any]) -> dict[str, Any]:
	"""guild_members に情報がなければ（登録した直後など）、Discord から名前とアイコンを取得する。取得できなければそのまま返す。"""
	token, guild_id = os.getenv("DISCORD_TOKEN"), os.getenv("DISCORD_GUILD_ID")
	if account["username"] is not None or not token or not guild_id:
		return account
	try:
		member = await fetch_guild_member(guild_id, account["discord_id"], token)
	except Exception as exc:
		logger.warning("Failed to fetch the Discord profile of a sub account (%s)", describe_exception(exc))
		return account
	return {**account, **{key: (member or {}).get(key) for key in ("username", "display_name", "avatar")}}


@router.post("/invites", dependencies=[Depends(require_member)])
async def create_invite(discord_id: str = Depends(_require_discord_id)) -> dict:
	"""サブアカウントの招待を発行する。トークンを返すのはこのときだけで、DB にはハッシュだけを保存する。"""
	await enforce_rate_limit(_invite_limiter, discord_id, "sub_account_invite")
	token = secrets.token_urlsafe(32)
	try:
		expires_at = await asyncio.to_thread(sub_account_repository.create_invite, discord_id, _hash_token(token))
	except SubAccountError as error:
		raise _http_error(error)
	return {"token": token, "expires_at": expires_at.isoformat()}


@router.get("", dependencies=[Depends(require_member)])
async def get_sub_accounts(discord_id: str = Depends(_require_discord_id)) -> dict:
	"""自分に紐づくサブアカウントの一覧と、招待を発行できるかを返す。"""
	accounts, types = await asyncio.gather(
		asyncio.to_thread(sub_account_repository.fetch_sub_accounts, discord_id),
		asyncio.to_thread(sub_account_repository.fetch_membership_types, discord_id),
	)
	eligible = sub_account_repository.is_eligible_owner(types)
	return {
		"sub_accounts": await asyncio.gather(*(_with_discord_profile(account) for account in accounts)),
		"limit": SUB_ACCOUNT_LIMIT,
		# 招待の対象になる種別か（サブアカウントと、member・OB/OG でない admin は false）
		"eligible": eligible,
		"can_invite": eligible and len(accounts) < SUB_ACCOUNT_LIMIT,
	}
