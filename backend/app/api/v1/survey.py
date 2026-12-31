"""本入会アンケートのエンドポイント（#310）

- POST /api/v1/survey/match: 仮入会の申請と照合できるか（補完の設問を表示するか）を返す
- POST /api/v1/survey: 回答を保存する。照合は Backend でやり直し、画面から送られた結果は使わない
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.v1.student import _ensure_registration_eligible, _generate_student_email
from app.core.auth import get_current_principal
from app.core.config import SURVEY_MATCH_RATE_LIMIT, SURVEY_MATCH_RATE_WINDOW_SECONDS
from app.core.errors import log_exception_without_message
from app.core.rate_limit import SlidingWindowRateLimiter, enforce_rate_limit
from app.db import repository
from app.services.member_survey import (
	MEMBER_SURVEY_VERSION,
	NO_MATCH,
	InvalidMemberSurveyError,
	MatchResult,
	match_provisional_request,
	validate_member_answers,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/survey", tags=["survey"])

_match_limiter = SlidingWindowRateLimiter(SURVEY_MATCH_RATE_LIMIT, SURVEY_MATCH_RATE_WINDOW_SECONDS)

# 本入会フォームの学生番号・氏名・学部学科と同じ制約（app/api/v1/student.py の StudentProfileRequest）
_STUDENT_NUMBER_PATTERN = r"^(?:[Aa]?\d{7}|[1234S][A-Za-z0-9]{7})$"


class SurveyApplicant(BaseModel):
	"""照合に使う、本入会フォームで入力された値（保存はしない）"""

	student_number: str = Field(..., pattern=_STUDENT_NUMBER_PATTERN)
	name: str = Field(..., min_length=1, max_length=100)
	department: str = Field(..., min_length=1, max_length=100)


class SurveyMatchResponse(BaseModel):
	matched: bool
	method: Literal["email", "name_department", "none"]
	needs_channel_questions: bool


class SurveyRequest(SurveyApplicant):
	version: Literal["2027-v1"]
	answers: dict[str, Any]


class SurveyResponse(BaseModel):
	id: int
	created_at: str | None


async def _match(applicant: SurveyApplicant) -> MatchResult:
	return await asyncio.to_thread(
		match_provisional_request,
		aoyama_email=_generate_student_email(applicant.student_number),
		name=applicant.name,
		department=applicant.department,
		find_by_email=repository.find_join_request_by_email,
		find_prospective_by_department=repository.find_prospective_join_requests_by_department,
	)


@router.post("/match", response_model=SurveyMatchResponse)
async def match_survey(req: SurveyApplicant, principal: dict = Depends(get_current_principal)) -> SurveyMatchResponse:
	"""仮入会の申請と照合できるかを返す。

	画面で入力された（本人確認前の）値で照合するため、他人の仮入会の有無を調べられないよう、
	入会資格（pre_member かつ入会費支払済み）のある本人だけが呼べ、回数も制限する。
	応答は照合できたか・照合の方法・補完の設問を表示するかだけで、仮入会の回答内容や氏名は返さない。
	"""
	discord_id = principal.get("discord_id")
	if not discord_id:
		raise HTTPException(status_code=401, detail="Discord account not linked")
	await _ensure_registration_eligible(discord_id)
	await enforce_rate_limit(_match_limiter, discord_id, "survey_match")

	try:
		result = await _match(req)
	except Exception as e:
		# 照合に使う氏名・メールアドレスを含みうるため、例外メッセージは出さない
		log_exception_without_message(logger, "match survey", e)
		raise HTTPException(status_code=500, detail="Failed to match provisional request")

	return SurveyMatchResponse(
		matched=result.method != "none",
		method=result.method,
		needs_channel_questions=result.needs_channel_questions,
	)


@router.post("/", response_model=SurveyResponse)
async def submit_survey(req: SurveyRequest, principal: dict = Depends(get_current_principal)) -> SurveyResponse:
	"""回答を保存する。Discord と連携済みの本人（または内部クライアント）だけが呼べる。"""
	discord_id = principal.get("discord_id")
	auth_type = principal.get("auth_type")
	# Allow internal/shared-secret clients (auth_type == "internal") to submit without a discord_id
	if not discord_id and auth_type != "internal":
		raise HTTPException(status_code=401, detail="Discord account not linked")

	try:
		answers = validate_member_answers(req.answers)
	except InvalidMemberSurveyError as exc:
		# 回答の内容は出さず、理由だけを出す
		logger.warning("Rejected invalid member survey: reason=%s", exc)
		raise HTTPException(status_code=422, detail="Invalid survey answers")

	try:
		match = await _match(req)
	except Exception as e:
		# 照合できなくても回答は保存する（照合の方法は none として記録する）
		log_exception_without_message(logger, "match survey on submit", e)
		match = NO_MATCH

	# Try to resolve profile by discord_id
	profile = await asyncio.to_thread(repository.get_student_profile, discord_id) if discord_id else None
	profile_id = profile.get("id") if profile else None
	student_number = profile.get("student_number") if profile else ""

	try:
		result = await asyncio.to_thread(
			repository.save_member_survey_response,
			profile_id,
			student_number or "",
			match.join_request_id,
			survey_version=MEMBER_SURVEY_VERSION,
			match_method=match.method,
			answers=answers,
			discord_id=discord_id,
		)
	except Exception as e:
		# 回答と学生番号を保存する処理のため、例外メッセージ（個人情報を含みうる）は出さない
		log_exception_without_message(logger, "save survey response", e)
		raise HTTPException(status_code=500, detail="Failed to save survey response")

	return SurveyResponse(id=result.get("id"), created_at=result.get("created_at"))
