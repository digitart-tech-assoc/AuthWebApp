"""役割: 開発環境専用 — ロール切替API

本番環境（FASTAPI_ENV=production など DEV_ENVS に含まれない環境）では自動的に無効化される。
ブラウザ上のDevRoleSwitcherモーダルから呼び出される。
ロールの切り替えは見かけの権限だけで、DB には書かない（app/core/dev_role_override.py）。
本入会を試すとき（/trial）だけ、記録を保存してから DB と Discord を変え、終わったら戻す（app/services/dev_trial.py。#471）。
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.core.auth import get_current_principal
from app.core.config import MembershipType
from app.core.dev_role_override import RoleOverride, get_role_override, is_dev_env, set_role_override
from app.db.dev_trial_repository import get_snapshot
from app.db.user_repository import is_paid_invitation
from app.services import dev_trial

logger = logging.getLogger(__name__)


def _verify_dev_env() -> None:
	"""本番環境や未設定環境では 404 を返し、APIを完全に遮断する（多層防御・ホワイトリスト方式）。"""
	if not is_dev_env():
		raise HTTPException(status_code=404, detail="Not Found")


router = APIRouter(
	prefix="/api/v1/dev",
	tags=["dev"],
	dependencies=[Depends(_verify_dev_env)],
)

# 許可するロール値
ALLOWED_ROLES = {"admin", "member", "pre_member", "obog", "sub_user", "none"}


class SwitchRoleRequest(BaseModel):
	"""ロール切替リクエスト"""
	role: str
	is_paid: bool = False


class SwitchRoleResponse(BaseModel):
	"""ロール切替レスポンス"""
	success: bool
	discord_id: str | None
	new_role: str
	is_paid: bool
	message: str


class StartTrialRequest(BaseModel):
	"""本入会を試し始めるリクエスト"""
	is_paid: bool = True


class TrialResponse(BaseModel):
	"""本入会を試す操作のレスポンス"""
	message: str


class CurrentDevState(BaseModel):
	"""現在のdev状態。current_role / is_paid は見かけ、real_role / real_is_paid は DB にある本来の値"""
	discord_id: str | None
	current_role: str
	is_paid: bool
	real_role: str
	real_is_paid: bool
	overridden: bool
	trial_active: bool
	available_roles: list[str]


@router.get("/state", response_model=CurrentDevState)
async def get_dev_state(
	principal: dict = Depends(get_current_principal),
) -> CurrentDevState:
	"""現在のユーザーのdev状態を取得する。"""
	discord_id = principal.get("discord_id")
	real_role = principal.get("real_app_role", "none") if discord_id else "none"
	real_is_paid = bool(discord_id) and await asyncio.to_thread(is_paid_invitation, discord_id)
	override = get_role_override(principal.get("sub", "")) if discord_id else None
	current = override or RoleOverride(real_role, real_is_paid)

	return CurrentDevState(
		discord_id=discord_id,
		current_role=current.role,
		is_paid=current.is_paid,
		real_role=real_role,
		real_is_paid=real_is_paid,
		overridden=override is not None,
		trial_active=bool(discord_id) and await asyncio.to_thread(get_snapshot, discord_id) is not None,
		available_roles=sorted(ALLOWED_ROLES),
	)


@router.post("/switch-role", response_model=SwitchRoleResponse)
async def switch_role(
	body: SwitchRoleRequest,
	principal: dict = Depends(get_current_principal),
) -> SwitchRoleResponse:
	"""見かけの権限を切り替える。本来の権限と同じものを選ぶと、切り替えをやめて元に戻す。"""
	discord_id = principal.get("discord_id")
	if not discord_id:
		raise HTTPException(
			status_code=400,
			detail="Discord IDが紐づいていないため、ロール切替できません。Discord OAuthでログインしてください。"
		)

	target_role = body.role
	if target_role not in ALLOWED_ROLES:
		raise HTTPException(
			status_code=400,
			detail=f"無効なロール: {target_role}。許可: {sorted(ALLOWED_ROLES)}"
		)

	logger.info(
		"[Dev] Role switch: user=%s, target_role=%s, is_paid=%s",
		principal.get("sub"), target_role, body.is_paid,
	)

	real_is_paid = await asyncio.to_thread(is_paid_invitation, discord_id)
	# 支払い状態を選べるのは pre_member だけなので、ほかの権限では比べない
	is_real = target_role == principal.get("real_app_role") and (
		target_role != MembershipType.PRE_MEMBER or body.is_paid == real_is_paid
	)
	set_role_override(principal["sub"], None if is_real else RoleOverride(target_role, body.is_paid))

	return SwitchRoleResponse(
		success=True,
		discord_id=discord_id,
		new_role=target_role,
		is_paid=real_is_paid if is_real else body.is_paid,
		message=(
			f"本来の権限（{target_role}）に戻しました" if is_real
			else f"見かけの権限を {target_role} に切り替えました{'（入会費支払済）' if body.is_paid else ''}"
		),
	)


def _require_discord_id(principal: dict) -> str:
	discord_id = principal.get("discord_id")
	if not discord_id:
		raise HTTPException(status_code=400, detail="Discord でログインしてください。")
	return discord_id


@router.post("/trial", response_model=TrialResponse)
async def start_trial(
	body: StartTrialRequest,
	principal: dict = Depends(get_current_principal),
) -> TrialResponse:
	"""自分の記録と Discord のロールを保存し、本入会の前の仮会員にする（DB と Discord を実際に変える）。"""
	discord_id = _require_discord_id(principal)
	logger.info("[Dev] Trial start: user=%s, is_paid=%s", principal.get("sub"), body.is_paid)
	result = await dev_trial.start(discord_id, body.is_paid)
	# admin のままだと登録済みの会員として扱われ、本入会の手順にならないため、見かけを仮会員にする
	set_role_override(
		principal["sub"], RoleOverride(MembershipType.PRE_MEMBER, body.is_paid) if result.keeps_admin else None,
	)
	message = (
		"記録を保存し、仮会員にしました" if result.roles_changed
		else "記録を保存して仮会員にしましたが、Discord のロールは変えられませんでした"
	)
	if result.keeps_admin:
		message += "。Discord に admin ロールが残っているため、見かけの権限も仮会員にしています"
	return TrialResponse(message=message)


@router.delete("/trial", response_model=TrialResponse)
async def finish_trial(principal: dict = Depends(get_current_principal)) -> TrialResponse:
	"""記録と Discord のロールを、試し始める前に戻す。"""
	discord_id = _require_discord_id(principal)
	logger.info("[Dev] Trial finish: user=%s", principal.get("sub"))
	await dev_trial.finish(discord_id)
	set_role_override(principal["sub"], None)
	return TrialResponse(message="記録と Discord のロールを、試す前に戻しました")
