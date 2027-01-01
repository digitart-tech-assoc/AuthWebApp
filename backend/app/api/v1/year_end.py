"""役割: 進級・卒業の確認の API（#353）"""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, model_validator

from app.api.v1.roles import fetch_unmanageable_role_ids
from app.core.auth import require_admin, require_member
from app.core.errors import log_exception_without_message
from app.core.exceptions import MembershipAssignmentError, YearEndError
from app.core.grade import academic_year
from app.core.year_end import is_valid_closing_date, review_year, startable_year
from app.core.shared_secret import verify_internal_authorization
from app.db import year_end_repository
from app.db.audit_repository import OP_YEAR_END_APPLY, AuditContext, get_audit_context
from app.services import year_end_posts

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/year-end", tags=["year-end"])


class StartRequest(BaseModel):
	closes_on: date


class ApplyRequest(BaseModel):
	fiscal_year: int
	plan_token: str


class ButtonAnswerRequest(BaseModel):
	fiscal_year: int
	discord_id: str
	answer: Literal["graduate", "graduate_school", "other"]


class OwnAnswerRequest(BaseModel):
	answer: Literal["stay", "leave"] | None
	after_leaving: Literal["obog", "withdraw"] | None = None

	@model_validator(mode="after")
	def _after_leaving_only_with_leave(self) -> OwnAnswerRequest:
		if (self.answer == "leave") != (self.after_leaving is not None):
			raise ValueError("after_leaving is required only when answer is leave")
		return self


def _http_error(error: YearEndError) -> HTTPException:
	return HTTPException(status_code=409, detail={"code": error.code, "message": error.response_detail})


@router.get("")
async def get_year_end(
	fiscal_year: int | None = Query(None, ge=2000, le=2100),
	_principal: dict = Depends(require_admin),
) -> dict:
	"""年度の対象者と回答の一覧（未回答を含む）を取得する（admin のみ）。年度を省くと、確認で扱う年度（4 月は前の年度）"""
	current = review_year()
	try:
		overview = await asyncio.to_thread(year_end_repository.get_overview, fiscal_year or current)
	except Exception as e:
		log_exception_without_message(logger, "get_year_end", e)
		raise HTTPException(status_code=500, detail="Failed to fetch year-end responses")
	return {
		**overview,
		"years": sorted({current, *overview["years"]}, reverse=True),
		"can_start": overview["round"] is None and startable_year() == overview["fiscal_year"],
	}


@router.post("/start")
async def start_year_end(payload: StartRequest, principal: dict = Depends(require_admin)) -> dict:
	"""今の年度の確認を始め、今の会員を対象者として保存して、Discord に投稿する（admin のみ。年度に 1 回）

	投稿に失敗しても、始めたことは取り消さない（posted が false になる。POST /post で投稿し直す）。
	"""
	fiscal_year = startable_year()
	try:
		if fiscal_year is None:
			raise YearEndError("not_in_season")
		if not is_valid_closing_date(payload.closes_on):
			raise YearEndError("invalid_closing_date")
		# 始めてから投稿できないと分かることがないよう、先に設定を確かめる
		settings = await asyncio.to_thread(year_end_posts.load_settings)
		count = await asyncio.to_thread(
			year_end_repository.start_round,
			fiscal_year,
			payload.closes_on,
			principal.get("discord_id") or principal.get("sub"),
		)
	except YearEndError as e:
		raise _http_error(e)
	except Exception as e:
		log_exception_without_message(logger, "start_year_end", e)
		raise HTTPException(status_code=500, detail="Failed to start year-end")
	logger.info("year-end started: fiscal_year=%s members=%d user=%s", fiscal_year, count, principal.get("sub"))
	posted = True
	try:
		await year_end_posts.post_round(fiscal_year, settings)
	except Exception as e:
		log_exception_without_message(logger, "start_year_end: post", e)
		posted = False
	return {"ok": True, "fiscal_year": fiscal_year, "members": count, "posted": posted}


@router.post("/post")
async def post_year_end(_principal: dict = Depends(require_admin)) -> dict:
	"""始めた確認のうち、まだ Discord に投稿していないお知らせ・回答ボタンを投稿する（admin のみ）"""
	fiscal_year = review_year()
	try:
		await year_end_posts.post_round(fiscal_year, await asyncio.to_thread(year_end_posts.load_settings))
	except YearEndError as e:
		raise _http_error(e)
	except Exception as e:
		log_exception_without_message(logger, "post_year_end", e)
		raise HTTPException(status_code=502, detail="Failed to post to Discord")
	return {"ok": True}


@router.post("/apply")
async def apply_year_end(
	payload: ApplyRequest,
	principal: dict = Depends(require_admin),
	audit: AuditContext = Depends(get_audit_context),
) -> dict:
	"""締め切った確認の回答を、DB の会員種別・学年・ロールの割当に反映する（admin のみ）

	Discord のロールには、次の push（POST /api/v1/roles/push）で反映する。
	"""
	# DB のトランザクションの中で Discord の応答を待たないよう、先に取得する（#418）
	unmanageable_role_ids = await fetch_unmanageable_role_ids()
	try:
		result = await asyncio.to_thread(
			year_end_repository.apply_round,
			payload.fiscal_year,
			payload.plan_token,
			audit.with_operation(OP_YEAR_END_APPLY),
			unmanageable_role_ids,
		)
	except YearEndError as e:
		raise _http_error(e)
	except MembershipAssignmentError as e:
		# 固定文言に Discord ID と種別名だけを埋めたもの（app/core/exceptions.py）。だれが原因かを画面に出す
		raise HTTPException(
			status_code=409,
			detail={"code": "membership_assignment_invalid", "message": e.response_detail, "discord_id": e.discord_id},
		)
	except Exception as e:
		log_exception_without_message(logger, "apply_year_end", e)
		raise HTTPException(status_code=500, detail="Failed to apply year-end responses")
	logger.info("year-end applied: fiscal_year=%s %s user=%s", payload.fiscal_year, result, principal.get("sub"))
	return {"ok": True, **result}


@router.post("/internal/answer")
async def save_button_answer(
	payload: ButtonAnswerRequest,
	authorization: str | None = Header(default=None),
) -> dict:
	"""内部用: Discord のボタンで選んだ回答を保存する（Discord ボット専用）。"""
	verify_internal_authorization(authorization)
	try:
		await asyncio.to_thread(
			year_end_repository.save_button_answer, payload.fiscal_year, payload.discord_id, payload.answer,
		)
	except YearEndError as e:
		raise _http_error(e)
	except Exception as e:
		log_exception_without_message(logger, "save_button_answer", e)
		raise HTTPException(status_code=500, detail="Failed to save the answer")
	return {"ok": True}


@router.get("/pending-leaves")
async def get_pending_leaves(_principal: dict = Depends(require_admin)) -> dict:
	"""退学・転出を届け出て、まだ会員のままの人の数を、年度ごとに取得する（admin のみ）"""
	try:
		return {"years": await asyncio.to_thread(year_end_repository.count_pending_leaves)}
	except Exception as e:
		log_exception_without_message(logger, "get_pending_leaves", e)
		raise HTTPException(status_code=500, detail="Failed to fetch pending leaves")


def _own_discord_id(principal: dict) -> str:
	discord_id = principal.get("discord_id")
	if not discord_id:
		raise HTTPException(status_code=401, detail="Discord account not linked")
	return discord_id


@router.get("/me")
async def get_own_year_end(principal: dict = Depends(require_member)) -> dict:
	"""本人の回答と、受付の状況を取得する（会員向け）"""
	discord_id = _own_discord_id(principal)
	try:
		return await asyncio.to_thread(year_end_repository.get_own_answer, review_year(), academic_year(), discord_id)
	except Exception as e:
		log_exception_without_message(logger, "get_own_year_end", e)
		raise HTTPException(status_code=500, detail="Failed to fetch the answer")


@router.put("/me")
async def put_own_year_end(payload: OwnAnswerRequest, principal: dict = Depends(require_member)) -> dict:
	"""本人の届け出（留年・休学、退学・転出）を保存する。answer が null なら取り消す（会員向け）

	退学・転出は、受付期間の外でも出せる。
	"""
	discord_id = _own_discord_id(principal)
	try:
		is_new_leave = await asyncio.to_thread(
			year_end_repository.save_own_answer,
			review_year(),
			academic_year(),
			discord_id,
			payload.answer,
			payload.after_leaving,
		)
	except YearEndError as e:
		raise _http_error(e)
	except Exception as e:
		log_exception_without_message(logger, "put_own_year_end", e)
		raise HTTPException(status_code=500, detail="Failed to save the answer")
	if is_new_leave:
		await year_end_posts.notify_leave()
	return {"ok": True}
