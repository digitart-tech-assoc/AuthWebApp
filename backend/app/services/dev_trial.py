"""役割: 開発環境専用 — 自分のアカウントで本入会を試す（DB と Discord のロールを切り替え、終わったら戻す。#471）"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import NamedTuple

from fastapi import HTTPException

from app.api.v1.roles import fetch_bot_role_control
from app.core.config import MembershipType
from app.core.errors import describe_exception
from app.core.membership_roles import membership_role_ids
from app.db.dev_trial_repository import DevTrialError, finish_trial, get_snapshot, start_trial
from app.services.discord_client import fetch_guild_member, fetch_guild_roles, set_member_roles

logger = logging.getLogger(__name__)


def _error(status_code: int, code: str, message: str) -> HTTPException:
	return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _discord_failed() -> HTTPException:
	return _error(502, "discord_failed", "Discord と通信できなかったため、何も変えていません")


async def _discord(discord_id: str) -> tuple[str, str, list[str], frozenset[str]]:
	"""(サーバーの ID, Bot のトークン, 今のロール, Bot が操作できないロール)。分からないまま変えないよう、1 つでも取れなければ止める。"""
	token = os.getenv("DISCORD_TOKEN") or os.getenv("DISCORD_BOT_TOKEN") or ""
	guild_id = os.getenv("DISCORD_GUILD_ID", "")
	if not token or not guild_id:
		raise _error(409, "discord_not_configured", "DISCORD_TOKEN と DISCORD_GUILD_ID が設定されていません")
	try:
		member, control = await asyncio.gather(fetch_guild_member(guild_id, discord_id, token), fetch_bot_role_control())
	except Exception as exc:
		logger.warning("[Dev] trial: failed to fetch from Discord (%s)", describe_exception(exc))
		raise _discord_failed()
	if control is None:
		raise _discord_failed()
	if member is None:
		raise _error(409, "not_in_server", "Discord のサーバーに参加していません")
	return guild_id, token, member["role_ids"], control.unmanageable


class StartResult(NamedTuple):
	roles_changed: bool
	"""Discord のロールまで変えられたか"""
	keeps_admin: bool
	"""Discord に admin ロールが残っているか。残っていると、定期的な照合で admin に戻る（admin_membership.py）"""


async def start(discord_id: str, is_paid: bool) -> StartResult:
	"""記録を保存して仮会員にする。"""
	guild_id, token, current, unmanageable = await _discord(discord_id)
	try:
		desired = await asyncio.to_thread(start_trial, discord_id, is_paid, guild_id, current, unmanageable)
	except DevTrialError as exc:
		raise _error(409, exc.code, str(exc))
	admin_role_ids = set(membership_role_ids()[MembershipType.ADMIN])
	try:
		await set_member_roles(guild_id, discord_id, desired, token)
	except Exception as exc:
		# 元のロールは保存済みのため、このまま試すことも、元に戻すこともできる
		logger.warning("[Dev] trial: failed to set roles on Discord (%s)", describe_exception(exc))
		return StartResult(False, not admin_role_ids.isdisjoint(current))
	return StartResult(True, not admin_role_ids.isdisjoint(desired))


async def finish(discord_id: str) -> None:
	"""Discord のロールと記録を、保存したときの状態に戻す。途中で失敗しても、保存は残るためやり直せる。"""
	snapshot = await asyncio.to_thread(get_snapshot, discord_id)
	if snapshot is None:
		raise _error(409, "not_started", "試していません")
	guild_id, token, current, unmanageable = await _discord(discord_id)
	if guild_id != snapshot.guild_id:
		raise _error(409, "guild_changed", "試し始めたときと DISCORD_GUILD_ID が違います")
	try:
		existing = {role["role_id"] for role in await fetch_guild_roles(guild_id, token)}
		# Bot が操作できないロールは今のまま、ほかは保存したときのロールにする（消されたロールは除く）
		desired = (set(current) & unmanageable) | ((set(snapshot.discord_role_ids) & existing) - unmanageable)
		if desired != set(current):
			await set_member_roles(guild_id, discord_id, sorted(desired), token)
	except Exception as exc:
		logger.warning("[Dev] trial: failed to restore roles on Discord (%s)", describe_exception(exc))
		raise _error(502, "discord_restore_failed", "Discord のロールを戻せませんでした。記録は保存したままです")
	try:
		await asyncio.to_thread(finish_trial, discord_id)
	except DevTrialError as exc:
		raise _error(409, exc.code, str(exc))
