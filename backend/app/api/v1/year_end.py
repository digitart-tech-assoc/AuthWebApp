"""役割: 進級・卒業の確認の API（#353）"""

from __future__ import annotations

import asyncio
import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.core.auth import require_admin
from app.core.errors import log_exception_without_message
from app.core.exceptions import YearEndError
from app.core.grade import academic_year
from app.core.year_end import is_valid_closing_date, startable_year
from app.db import year_end_repository

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/year-end", tags=["year-end"])


class StartRequest(BaseModel):
	closes_on: date


def _http_error(error: YearEndError) -> HTTPException:
	return HTTPException(status_code=409, detail={"code": error.code, "message": error.response_detail})


@router.get("")
async def get_year_end(
	fiscal_year: int | None = Query(None, ge=2000, le=2100),
	_principal: dict = Depends(require_admin),
) -> dict:
	"""年度の対象者と回答の一覧（未回答を含む）を取得する（admin のみ）。年度を省くと今の年度"""
	current = academic_year()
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
	"""今の年度の確認を始め、今の会員を対象者として保存する（admin のみ。年度に 1 回）"""
	fiscal_year = startable_year()
	try:
		if fiscal_year is None:
			raise YearEndError("not_in_season")
		if not is_valid_closing_date(payload.closes_on):
			raise YearEndError("invalid_closing_date")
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
	return {"ok": True, "fiscal_year": fiscal_year, "members": count}
