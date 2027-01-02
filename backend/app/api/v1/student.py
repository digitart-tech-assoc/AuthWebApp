"""役割: 学生登録・入会フォーム API"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import uuid
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.v1.roles import fetch_unmanageable_role_ids
from app.core.auth import get_current_principal, has_member_privilege
from app.core.bot_url import get_bot_sync_endpoint
from app.core.config import (
	OTP_EXPIRY_MINUTES,
	OTP_EXPIRY_SECONDS,
	OTP_SEND_RATE_LIMIT,
	OTP_SEND_RATE_WINDOW_SECONDS,
	OTP_VERIFY_RATE_LIMIT,
	MembershipType,
)
from app.core.dev_role_override import get_role_override
from app.core.errors import log_exception_without_message
from app.core.exceptions import (
	OTPTooManyAttemptsError,
	OTPVerificationBusyError,
	RegistrationNotEligibleError,
	StudentEmailNotVerifiedError,
	StudentNumberBeforeEntranceError,
	StudentNumberTakenError,
)
from app.core.grade import MAX_GRADE, max_grade
from app.core.membership_roles import membership_role_ids
from app.core.rate_limit import SlidingWindowRateLimiter, enforce_rate_limit
from app.db.audit_repository import (
	ACTION_UPDATE,
	OP_STUDENT_PROFILE,
	SYSTEM_DISCORD,
	TARGET_MEMBER_ROLES,
	AuditContext,
	AuditLog,
	get_audit_context,
	record_discord_audit_safely,
)
from app.utils.otp import generate_otp_code, hash_otp_code
from app.db.membership_repository import is_pre_member
from app.db import student_repository
from app.services.brevo_client import BrevoClient
from app.services.discord_client import add_role_to_member, redact_snowflakes
from app.services.profile_role_sync import apply_role_plans



router = APIRouter(prefix="/api/v1/student", tags=["student"])

logger = logging.getLogger(__name__)

# OTP メール送信の連打による Brevo クレジットの枯渇・メール爆撃を防ぐ（#82）。
# キーは discord_id だけにする（同じネットワークの利用者どうしが上限を共有しないよう、IP は使わない）
_otp_send_limiter = SlidingWindowRateLimiter(OTP_SEND_RATE_LIMIT, OTP_SEND_RATE_WINDOW_SECONDS)
# OTP 検証の並行リクエストによるコネクションプールの枯渇を防ぐ（#126）
_otp_verify_limiter = SlidingWindowRateLimiter(OTP_VERIFY_RATE_LIMIT, OTP_SEND_RATE_WINDOW_SECONDS)


# ============================================================================
# Pydantic Models
# ============================================================================

class ValidateEligibilityResponse(BaseModel):
	is_discord_linked: bool
	is_pre_member: bool
	is_paid: bool
	can_register: bool
	reason: str


class SendOTPRequest(BaseModel):
	# Accept either legacy numeric form (A2312345 / 2312345) or the pre-member style
	# that starts with 1/2/3/4/S followed by 7 alphanumeric chars (frontend STUDENT_ID_PATTERN).
	student_number: str = Field(
		...,
		pattern=r"^(?:[Aa]?\d{7}|[1234S][A-Za-z0-9]{7})$",
		description="学生番号 (e.g., A2312345, 2312345, or 1A234567)",
	)
	name: str = Field(..., min_length=1, max_length=100)


class SendOTPResponse(BaseModel):
	email_aoyama: str
	message: str
	expires_in_seconds: int


class VerifyOTPRequest(BaseModel):
	code: str = Field(..., pattern=r"^\d{6}$", description="OTPコード (6-digit)")


class VerifyOTPResponse(BaseModel):
	verified: bool
	message: str


class StudentProfileRequest(BaseModel):
	student_number: str = Field(..., pattern=r"^(?:[Aa]?\d{7}|[1234S][A-Za-z0-9]{7})$")
	name: str = Field(..., min_length=1, max_length=100)
	furigana: str = Field(..., min_length=1, max_length=100)
	department: str = Field(..., min_length=1, max_length=100)
	gender: str | None = None
	phone: str = Field(..., pattern=r"^\d{10,11}$", description="電話番号 (10-11 digits)")
	# 省略すると、新規入会のときと学生番号が変わるときだけ学生番号から計算し、それ以外は今の学年を保つ（#350）。
	# null を送ると空欄にする。課程の範囲は create_student_profile で確認する（モデル全体の検証でエラーにすると、
	# 422 の応答に氏名や電話番号を含むリクエスト全体が入るため）
	grade: int | None = Field(None, ge=1, le=MAX_GRADE)


class StudentProfileResponse(BaseModel):
	profile_id: str
	student_number: str
	name: str
	email_aoyama: str
	grade: int | None
	message: str


class StudentProfileGetResponse(BaseModel):
	student_number: str
	name: str
	furigana: str
	department: str
	gender: str | None
	phone: str
	email_aoyama: str
	grade: int | None


# ============================================================================
# Helper Functions
# ============================================================================

def _generate_student_email(student_number: str) -> str:
	"""学生番号から大学メールアドレスを生成
	Examples: A2312345 → a2312345@aoyama.ac.jp
	"""
	# フロントエンドの buildAoyamaEmail と同じルールを適用します。
	# - 先頭が 1/2/3/4/S の場合はマップ {1:a,2:b,3:c,4:d,S:s} を使う
	# - それ以外は従来通り先頭に 'a' を付与して小文字化する
	s = student_number.strip()

	# pre-member スタイルの先頭マップ
	# 1: 学部 / 2: 短期大学（推定） / 3: 修士・博士前期 / 4: 博士・博士後期 / S: 専門職大学院
	head_map = {"1": "a", "2": "b", "3": "c", "4": "d", "S": "s"}
	if len(s) >= 1:
		first = s[0].upper()
		tail = s[1:].lower()
		prefix = head_map.get(first)
		if prefix:
			return f"{prefix}{tail}@aoyama.ac.jp"

	# デフォルトの正規化（例: A2312345 or 2312345 -> a2312345）
	normalized = s.lower()
	if not normalized.startswith("a"):
		normalized = "a" + normalized
	return f"{normalized}@aoyama.ac.jp"


def _is_pre_member(discord_id: str) -> bool:
	"""Discord IDが pre_member リストにあるか確認（user_memberships テーブルから取得）"""
	return is_pre_member(discord_id)


def _is_paid_invitation(discord_id: str) -> bool:
	"""Discord IDが支払済リストにあるか確認"""
	return student_repository.is_paid_invitation(discord_id)


async def _ensure_registration_eligible(discord_id: str) -> None:
	"""入会資格（pre_member かつ入会費支払済み）をサーバーサイドで強制検証する。

	満たさない場合は 403 を送出し、後続処理を中断する。
	"""
	is_pre = await asyncio.to_thread(_is_pre_member, discord_id)
	if not is_pre:
		raise HTTPException(status_code=403, detail="入会予定者リストに登録されていません")

	is_paid = await asyncio.to_thread(_is_paid_invitation, discord_id)
	if not is_paid:
		raise HTTPException(status_code=403, detail="入会費の支払いが確認できません")


def _is_registered(principal: dict[str, Any]) -> bool:
	"""登録済みの人として扱うか。開発用の見かけの権限だけが会員の人は、新規入会として扱い、入会資格を DB で確かめる（#471）。"""
	app_role = principal.get("app_role")
	return has_member_privilege(app_role) and has_member_privilege(principal.get("real_app_role", app_role))


async def _ensure_can_verify_email(principal: dict[str, Any], discord_id: str) -> None:
	"""大学メールの OTP を使える人か（入会資格がある人、または学生番号を変える会員。#359）を確認する。

	学生情報を登録できないサブアカウントは、会員でも使えない。
	"""
	if "sub_user" in (principal.get("app_role"), principal.get("real_app_role")):
		raise HTTPException(status_code=403, detail="サブアカウントでは学生情報を登録できません")
	if not _is_registered(principal):
		await _ensure_registration_eligible(discord_id)


def _get_student_profile(discord_id: str) -> dict[str, Any] | None:
	"""既存の学生プロフィール取得"""
	return student_repository.get_student_profile(discord_id)


# ============================================================================
# Discord Bot Notification (同期待機版)
# ============================================================================

async def _notify_discord_bot_sync(discord_id: str) -> bool:
	"""Discord ボットに同期的に member ロール同期を要求
	
	/roles エンドポイントと同じ方式で、DB commit 直後に同期的に待機する。
	タイムアウトを 10秒に統一し、ボット側の応答を確実に待つ。
	
	Args:
		discord_id: ロール付与対象のユーザー Discord ID
	
	Returns:
		同期成功時 True、失敗時 False
	"""
	try:
		shared_secret = os.getenv("SHARED_SECRET", "")
		endpoint = get_bot_sync_endpoint()
		
		logger.info("Calling Discord bot sync endpoint: %s", endpoint)
		
		async with httpx.AsyncClient(timeout=10.0) as client:  # タイムアウト統一: 10秒
			response = await client.post(
				endpoint,
				json={"action": "sync_roles"},
				headers={"Authorization": f"Bearer {shared_secret}"},
			)
			
			if response.status_code == 200:
				result = response.json()
				# result の errors には Discord ID が含まれるため、件数だけを出す
				summary = result.get("result", {}) if isinstance(result, dict) else {}
				logger.info(
					"Bot sync succeeded: added=%s, removed=%s, errors=%d",
					summary.get("added"), summary.get("removed"), len(summary.get("errors") or []),
				)
				return True
			else:
				logger.warning("Bot sync failed: status=%s", response.status_code)
				return False
	
	except httpx.TimeoutException as e:
		logger.error("Bot sync timeout: error=%s", e)
		return False
	except Exception as e:
		logger.exception("Bot sync error: error=%s", e)
		return False


# ============================================================================
# Endpoints
# ============================================================================

@router.post("/validate-eligibility", response_model=ValidateEligibilityResponse)
async def validate_eligibility(
	principal: dict = Depends(get_current_principal),
) -> ValidateEligibilityResponse:
	"""入会資格を確認する。
	以下をすべて満たす必要がある：
	1. Discord がリンクされている
	2. pre_member リストに登録されている
	3. 支払済みリストに登録されている
	"""
	discord_id = principal.get("discord_id")

	if not discord_id:
		return ValidateEligibilityResponse(
			is_discord_linked=False,
			is_pre_member=False,
			is_paid=False,
			can_register=False,
			reason="Discord アカウントがリンクされていません",
		)

	# 開発用の見かけの権限は、この画面の表示にだけ使う。認証コードの送信と登録は、DB の本来の値で確かめる（#471）
	override = get_role_override(principal.get("sub", ""))
	if override:
		is_pre_member = override.role == MembershipType.PRE_MEMBER
		is_paid = override.is_paid
	else:
		is_pre_member = await asyncio.to_thread(_is_pre_member, discord_id)
		is_paid = await asyncio.to_thread(_is_paid_invitation, discord_id)

	can_register = is_pre_member and is_paid

	if not is_pre_member:
		reason = "入会予定者リストに登録されていません"
	elif not is_paid:
		reason = "入会費の支払いが確認できません"
	else:
		reason = "すべての条件を満たしています"

	return ValidateEligibilityResponse(
		is_discord_linked=True,
		is_pre_member=is_pre_member,
		is_paid=is_paid,
		can_register=can_register,
		reason=reason,
	)


@router.post("/otp/send", response_model=SendOTPResponse)
async def send_otp(
	req: SendOTPRequest,
	principal: dict = Depends(get_current_principal),
) -> SendOTPResponse:
	"""大学メールに OTP を送信する"""
	discord_id = principal.get("discord_id")
	if not discord_id:
		raise HTTPException(status_code=401, detail="Discord account not linked")

	await _ensure_can_verify_email(principal, discord_id)

	await enforce_rate_limit(_otp_send_limiter, f"discord_id:{discord_id}", "student otp send")

	logger.info("send_otp called: user=%s", principal.get("sub"))

	email_aoyama = _generate_student_email(req.student_number)
	otp_code = generate_otp_code()

	# OTP レコードを DB に保存（bcrypt ハッシュ化: CPU-bound 処理を別スレッドにオフロード）
	code_hash = await asyncio.to_thread(hash_otp_code, otp_code)
	await asyncio.to_thread(
		student_repository.create_otp_record, discord_id, email_aoyama, code_hash, OTP_EXPIRY_MINUTES
	)

	# メール送信
	try:
		brevo = BrevoClient()
		result = await brevo.send_otp_email(
			email=email_aoyama,
			code=otp_code,
			form_type="full-registration",
			expires_in_minutes=OTP_EXPIRY_MINUTES,
		)
		if result.get("status") != "success":
			# 失敗の内容は BrevoClient がログに出している（応答本文には宛先のメールアドレスが含まれうる）
			raise RuntimeError("Brevo returned a failure status")
	except Exception as e:
		log_exception_without_message(logger, "send student OTP", e)
		raise HTTPException(status_code=500, detail="Failed to send OTP")

	return SendOTPResponse(
		email_aoyama=email_aoyama,
		message="OTP を送信しました。メールを確認してください",
		expires_in_seconds=OTP_EXPIRY_SECONDS,
	)


@router.post("/otp/verify", response_model=VerifyOTPResponse)
async def verify_otp(
	req: VerifyOTPRequest,
	principal: dict = Depends(get_current_principal),
) -> VerifyOTPResponse:
	"""OTP コードを検証する（ロールの割当・会員種別は変えない）"""
	discord_id = principal.get("discord_id")
	if not discord_id:
		raise HTTPException(status_code=401, detail="Discord account not linked")

	# 入会資格の確認も DB を使うため、その前に制限する
	await enforce_rate_limit(_otp_verify_limiter, f"discord_id:{discord_id}", "student otp verify")

	# OTP 試行回数を消費させないよう、検証前に、使える人かを確認する
	await _ensure_can_verify_email(principal, discord_id)

	logger.info("verify_otp called: user=%s", principal.get("sub"))
	
	try:
		is_valid = await asyncio.to_thread(
			student_repository.verify_otp_transactional,
			discord_id,
			req.code
		)
	except OTPTooManyAttemptsError:
		raise HTTPException(status_code=429, detail="Too many attempts. Please request a new OTP.")
	except OTPVerificationBusyError as e:
		# 自前の例外で、文言は固定（OTPVerificationBusyError の既定メッセージ）
		raise HTTPException(status_code=409, detail=str(e))
	except ValueError:
		# 該当なし・期限切れのいずれか
		raise HTTPException(status_code=400, detail="OTP not found or expired. Please request a new one.")

	if is_valid is student_repository.OTPVerificationResult.ALREADY_VERIFIED:
		return VerifyOTPResponse(verified=True, message="OTP already verified")

	if is_valid is student_repository.OTPVerificationResult.INVALID:
		raise HTTPException(status_code=400, detail="Incorrect OTP code.")

	# ロールの割当は、本会員化（プロフィール送信）と同じトランザクションで変える（#251）。
	# ここで変えると、プロフィール送信前の push と sync で member ロールと member の行が作られる

	return VerifyOTPResponse(
		verified=True,
		message="OTP 認証完了",
	)


@router.post("/profile", response_model=StudentProfileResponse)
async def create_student_profile(
	req: StudentProfileRequest,
	principal: dict = Depends(get_current_principal),
	audit: AuditContext = Depends(get_audit_context),
) -> StudentProfileResponse:
	"""学生プロフィールを保存する"""
	audit = audit.with_operation(OP_STUDENT_PROFILE)
	discord_id = principal.get("discord_id")
	if not discord_id:
		raise HTTPException(status_code=401, detail="Discord account not linked")

	if req.grade is not None and req.grade > max_grade(req.student_number):
		raise HTTPException(status_code=422, detail="選べる学年の範囲を外れています")

	logger.info("create_student_profile called: user=%s", principal.get("sub"))
	# 新規入会者は入会資格と OTP 検証済みであることを確認する
	# （既に会員向け機能を利用できる場合はプロフィール更新とみなしスキップ。サブアカウントは保存時に拒否する。#341）
	is_registered = _is_registered(principal)

	if not is_registered:
		await _ensure_registration_eligible(discord_id)
		verified_otp = await asyncio.to_thread(student_repository.get_latest_verified_otp, discord_id)
		if verified_otp is None or not verified_otp["verified"]:
			raise HTTPException(status_code=400, detail=student_repository.OTP_NOT_VERIFIED)

	email_aoyama = _generate_student_email(req.student_number)

	configured_role_ids = membership_role_ids()
	member_role_ids = list(configured_role_ids[MembershipType.MEMBER])
	pre_member_role_id = next(iter(configured_role_ids[MembershipType.PRE_MEMBER]), None)
	sub_user_role_ids = list(configured_role_ids[MembershipType.SUB_USER])

	# DB のトランザクションの中で Discord の応答を待たないよう、先に取得する（#418）
	unmanageable_role_ids = await fetch_unmanageable_role_ids()

	# 資格確認後に失効・削除された場合に備え、本会員化と同一トランザクションで再検証する。
	# OTP の宛先と学生番号（email_aoyama）の一致も、同じトランザクションで確認する（#360）
	try:
		profile_id, promoted, grade, role_plans = await asyncio.to_thread(
			student_repository.upsert_student_profile_and_promote,
			profile_id=f"prof_{uuid.uuid4().hex[:12]}",
			discord_id=discord_id,
			student_number=req.student_number,
			name=req.name,
			furigana=req.furigana,
			department=req.department,
			gender=req.gender,
			phone=req.phone,
			email_aoyama=email_aoyama,
			member_role_ids=member_role_ids,
			require_eligibility=not is_registered,
			audit=audit,
			pre_member_role_id=pre_member_role_id,
			sub_user_role_ids=sub_user_role_ids,
			grade=req.grade,
			grade_specified="grade" in req.model_fields_set,
			unmanageable_role_ids=unmanageable_role_ids,
		)
	except RegistrationNotEligibleError as e:
		# 自前の例外で、文言は固定（student_repository で定めた、入会資格の不足・サブアカウントの拒否理由）
		raise HTTPException(status_code=403, detail=str(e))
	except StudentEmailNotVerifiedError as e:
		# 自前の例外で、文言は固定（メールアドレス・学生番号は含めない）
		raise HTTPException(status_code=400, detail=str(e))
	except StudentNumberTakenError:
		# 409 はほかの理由でも返すため、画面は code で見分ける
		raise HTTPException(status_code=409, detail={"code": "student_number_taken"})
	except StudentNumberBeforeEntranceError as e:
		# 自前の例外で、文言は固定（StudentNumberBeforeEntranceError の既定メッセージ）
		raise HTTPException(status_code=409, detail=str(e))

	# DB commit 直後に Discord 側の会員ロールを当該学生に直接付与する。
	# 本会員化しなかった場合（登録済みの会員のプロフィール更新）は付与しない（obog に member ロールを付けない, #251）
	token = os.getenv("DISCORD_TOKEN") or os.getenv("DISCORD_BOT_TOKEN")
	guild_id = os.getenv("DISCORD_GUILD_ID")
	if promoted and token and guild_id and member_role_ids:
		logger.info("DB commit completed; applying member roles to Discord member: user=%s", principal.get("sub"))
		for role_id in member_role_ids:
			try:
				await add_role_to_member(guild_id, discord_id, role_id, token)
				logger.info("Successfully assigned role %s to student %s on Discord", role_id, principal.get("sub"))
				await record_discord_audit_safely(audit, [AuditLog(
					SYSTEM_DISCORD, TARGET_MEMBER_ROLES, discord_id, ACTION_UPDATE, None, {"added": [role_id], "removed": []},
				)])
			except Exception as e:
				logger.warning("Failed to assign role %s to student %s on Discord: %s", role_id, principal.get("sub"), redact_snowflakes(e))
	if token and guild_id:
		await apply_role_plans(guild_id, token, discord_id, role_plans, audit)

	return StudentProfileResponse(
		profile_id=profile_id,
		student_number=req.student_number,
		name=req.name,
		email_aoyama=email_aoyama,
		grade=grade,
		message="登録完了。本会員として登録されました",
	)


@router.get("/profile", response_model=StudentProfileGetResponse)
async def get_student_profile(
	principal: dict = Depends(get_current_principal),
) -> StudentProfileGetResponse:
	"""Pre-member として登録済みの学生情報を取得する"""
	discord_id = principal.get("discord_id")
	if not discord_id:
		raise HTTPException(status_code=401, detail="Discord account not linked")

	profile = await asyncio.to_thread(_get_student_profile, discord_id)
	if profile is None:
		raise HTTPException(status_code=404, detail="Profile not found")

	return StudentProfileGetResponse(
		student_number=profile["student_number"],
		name=profile["name"],
		furigana=profile["furigana"],
		department=profile["department"],
		gender=profile["gender"],
		phone=profile["phone"],
		email_aoyama=profile["email_aoyama"],
		grade=profile["grade"],
	)
