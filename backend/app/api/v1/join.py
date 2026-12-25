"""役割: OTP認証 & Join申請エンドポイント"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import logging
import os
import secrets
import traceback
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.auth import get_current_principal
from app.core.config import (
	JOIN_DISCORD_RATE_LIMIT,
	JOIN_DISCORD_RATE_WINDOW_SECONDS,
	JOIN_REQUEST_RATE_LIMIT,
	JOIN_REQUEST_RATE_WINDOW_SECONDS,
	JOIN_REQUEST_RELAXED_RATE_LIMIT,
	JOIN_VERIFY_RATE_LIMIT,
	JOIN_VERIFY_RELAXED_RATE_LIMIT,
	RATE_LIMIT_RELAXED_NETWORKS,
)
from app.core.errors import describe_exception, log_exception_without_message
from app.core.exceptions import OTPTooManyAttemptsError, OTPVerificationBusyError
from app.core.rate_limit import SlidingWindowRateLimiter, enforce_rate_limit, get_client_ip, is_in_networks
from app.db import repository
from app.services.brevo_client import BrevoClient
from app.services.discord_client import add_guild_member, create_channel_invite
from app.services.provisional_survey import sanitize_join_metadata
from app.utils.otp import generate_otp_code, hash_otp_code

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/join", tags=["join"])

# OTP メール送信の連打による Brevo クレジットの枯渇を防ぐ（#82）。公開エンドポイントのため IP 単位。
# 大学のネットワークからは、同じ IP を多くの利用者が共有するため緩めた上限で別に数える
_request_limiter = SlidingWindowRateLimiter(JOIN_REQUEST_RATE_LIMIT, JOIN_REQUEST_RATE_WINDOW_SECONDS)
_relaxed_request_limiter = SlidingWindowRateLimiter(JOIN_REQUEST_RELAXED_RATE_LIMIT, JOIN_REQUEST_RATE_WINDOW_SECONDS)
# OTP 検証の並行リクエストによるコネクションプールの枯渇を防ぐ（#126）。IP 単位と申請単位の両方で数える
_verify_limiter = SlidingWindowRateLimiter(JOIN_VERIFY_RATE_LIMIT, JOIN_REQUEST_RATE_WINDOW_SECONDS)
_relaxed_verify_limiter = SlidingWindowRateLimiter(JOIN_VERIFY_RELAXED_RATE_LIMIT, JOIN_REQUEST_RATE_WINDOW_SECONDS)
_verify_per_request_limiter = SlidingWindowRateLimiter(JOIN_VERIFY_RATE_LIMIT, JOIN_REQUEST_RATE_WINDOW_SECONDS)
_discord_limiter = SlidingWindowRateLimiter(JOIN_DISCORD_RATE_LIMIT, JOIN_DISCORD_RATE_WINDOW_SECONDS)
_relaxed_networks = [ipaddress.ip_network(network) for network in RATE_LIMIT_RELAXED_NETWORKS]


# ==================== Request Models ====================

class JoinRequestCreate(BaseModel):
	"""OTP送信リクエスト"""
	email: EmailStr
	confirm_email: EmailStr
	name: str = Field(..., min_length=1, max_length=100)
	form_type: str  # "prospective-student", "contact"
	metadata: dict | None = None  # form-specific fields (year, etc.)

	@field_validator("name", mode="before")
	@classmethod
	def _strip_name(cls, value: object) -> object:
		return value.strip() if isinstance(value, str) else value

	@field_validator("name")
	@classmethod
	def _reject_control_chars(cls, value: str) -> str:
		# 制御文字や、表示順を変える書式文字などを拒否する
		if any(unicodedata.category(ch).startswith("C") for ch in value):
			raise ValueError("name contains invalid characters")
		return value


class JoinVerifyRequest(BaseModel):
	"""OTP検証リクエスト"""
	join_request_id: str
	otp_code: str


class JoinDiscordRequest(BaseModel):
	"""「Discord で参加」のリクエスト。どちらの値もログ・DB に残さない"""
	link_token: str = Field(min_length=1, max_length=100)
	provider_token: str = Field(min_length=1, max_length=500)


# ==================== Response Models ====================

class JoinRequestResponse(BaseModel):
	"""OTP送信レスポンス"""
	id: str
	email: str
	name: str
	form_type: str
	status: str
	message: str


class JoinVerifyResponse(BaseModel):
	"""OTP検証レスポンス"""
	status: str
	message: str
	discord_invite_url: str | None = None
	# 「Discord で参加」で、申請と Discord アカウントを結び付けるための使い切りトークン（#347）
	discord_link_token: str | None = None


class JoinDiscordResponse(BaseModel):
	"""「Discord で参加」のレスポンス"""
	# サーバーに参加しているか。False なら招待リンクから参加してもらう（申請との結び付けは済んでいる）
	joined: bool


def _hash_link_token(token: str) -> str:
	# 256 ビットの乱数で総当たりできないため、OTP と違い、検索できる SHA-256 で足りる
	return hashlib.sha256(token.encode()).hexdigest()


# ==================== Endpoints ====================

@router.post("/request", response_model=JoinRequestResponse)
async def request_otp(req: JoinRequestCreate, request: Request) -> JoinRequestResponse:
	"""OTP送信エンドポイント
	
	1. 入学見込みフォームの受け付け期間チェック（form_type=prospective-studentの場合）
	2. メール重複チェック
	3. join_requests 作成
	4. OTP コード生成・ハッシュ化
	5. otp_codes 作成
	6. Brevo で OTP メール送信
	"""
	# 入学見込みフォームの受け付け期間チェック（毎年2月1日～4月5日）
	if req.form_type == "prospective-student" and not repository.is_prospective_form_open():
		raise HTTPException(status_code=403, detail="入学見込み仮入会は現在受け付けておりません。期間は毎年2月1日～4月5日です。")
	
	# Email 一致チェック
	if req.email != req.confirm_email:
		raise HTTPException(status_code=400, detail="Emails do not match")

	# 入学見込みフォームは入学予定年度（metadata.year、整数）を必須とする
	if req.form_type == "prospective-student":
		year = (req.metadata or {}).get("year")
		if not isinstance(year, int) or isinstance(year, bool):
			raise HTTPException(status_code=400, detail="metadata.year is required for prospective-student")

	# アンケートの回答（metadata.survey）と流入元（metadata.src）は、不正なら捨てて申請は通す（#309）
	metadata = sanitize_join_metadata(req.metadata)

	# メールアドレス形式チェック（Pydantic EmailStr で既に検証）

	client_ip = get_client_ip(request)
	limiter = _relaxed_request_limiter if is_in_networks(client_ip, _relaxed_networks) else _request_limiter
	await enforce_rate_limit(limiter, f"ip:{client_ip}", "join request")

	try:
		# Join request 作成
		join_request = await asyncio.to_thread(
			repository.create_join_request,
			email=req.email,
			name=req.name,
			form_type=req.form_type,
			metadata=metadata,
		)
	except ValueError:
		# 例外メッセージには申請者のメールアドレスが含まれるため、レスポンスには固定文言だけを返す
		raise HTTPException(status_code=409, detail="Email already registered")

	try:
		# OTP コード生成＆ハッシュ化
		otp_code = generate_otp_code()
		code_hash = await asyncio.to_thread(hash_otp_code, otp_code)

		# OTP コード保存
		await asyncio.to_thread(
			repository.create_otp_code,
			join_request_id=join_request["id"],
			code_hash=code_hash,
			expires_in_minutes=15,
		)

		# Brevo で OTP メール送信
		brevo = BrevoClient()
		result = await brevo.send_otp_email(
			email=req.email,
			code=otp_code,
			form_type=req.form_type,
		)

		if result.get("status") != "success":
			# 失敗の内容は BrevoClient がログに出している（応答本文には宛先のメールアドレスが含まれうる）
			raise HTTPException(status_code=500, detail="Failed to send OTP email")

		# 認証済みの申請への再申請では既存の行が返るが、その氏名・区分・状態を応答に入れると、
		# メールアドレスだけで登録者の情報を調べられてしまう（#316）。
		# id 以外は送信者自身が送った値と固定の状態だけを返す
		return JoinRequestResponse(
			id=join_request["id"],
			email=req.email,
			name=req.name,
			form_type=req.form_type,
			status="pending",
			message=f"OTP code sent to {req.email}. Please check your email.",
		)

	except HTTPException:
		raise
	except Exception as e:
		log_exception_without_message(logger, "join request", e)
		raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/verify", response_model=JoinVerifyResponse)
async def verify_otp(req: JoinVerifyRequest, request: Request) -> JoinVerifyResponse:
	"""OTP検証エンドポイント
	
	1. OTP コード検証（有効期限、試行回数、コード値）
	2. 検証成功時: join_request status を "verified" に更新
	3. Discord 招待 URL を生成（スタブ）
	"""
	client_ip = get_client_ip(request)
	limiter = _relaxed_verify_limiter if is_in_networks(client_ip, _relaxed_networks) else _verify_limiter
	# IP 単位を先に確認する。join_request_id は呼び出し側が自由に決められるため、記録するキーの数を IP の上限で抑える
	await enforce_rate_limit(limiter, f"ip:{client_ip}", "join verify")
	await enforce_rate_limit(_verify_per_request_limiter, f"join_request_id:{req.join_request_id}", "join verify")

	link_token = secrets.token_urlsafe(32)
	try:
		# OTP 検証
		await asyncio.to_thread(
			repository.verify_otp,
			join_request_id=req.join_request_id,
			code_plain=req.otp_code,
			link_token_hash=_hash_link_token(link_token),
		)
	except OTPTooManyAttemptsError:
		raise HTTPException(status_code=429, detail="Maximum OTP attempts exceeded")
	except OTPVerificationBusyError as e:
		# 自前の例外で、文言は固定（OTPVerificationBusyError の既定メッセージ）
		raise HTTPException(status_code=409, detail=str(e))
	except ValueError:
		# 該当なし・期限切れ・不一致のいずれか
		raise HTTPException(status_code=400, detail="Invalid or expired OTP code")

	# Discord 招待 URL 生成（現在はスタブ）
	# Attempt to create a single-use invite that expires in 1 week.
	DISCORD_BOT_TOKEN = os.getenv("DISCORD_TOKEN")
	DISCORD_INVITE_CHANNEL_ID = os.getenv("DISCORD_INVITE_CHANNEL_ID")
	discord_invite_url = None
	if DISCORD_BOT_TOKEN and DISCORD_INVITE_CHANNEL_ID:
		try:
			invite = await create_channel_invite(DISCORD_INVITE_CHANNEL_ID, DISCORD_BOT_TOKEN, max_uses=1, max_age_seconds=7 * 24 * 60 * 60)
			code = invite.get("code") or invite.get("id")
			if code:
				discord_invite_url = f"https://discord.gg/{code}"
		except Exception as exc:
			logger.warning("Failed to create Discord channel invite: %s", exc, exc_info=True)
			discord_invite_url = None

	# If we have a discord invite URL, attempt to email it to the user
	if discord_invite_url:
		try:
			brevo = BrevoClient()
			join_req = await asyncio.to_thread(repository.get_join_request, req.join_request_id)
			if join_req:
				email = join_req.get("email")
				try:
					result = await brevo.send_invite_email(email=email, invite_url=discord_invite_url, form_type=join_req.get("form_type"))
					if result.get("status") != "success":
						# error にはメールアドレスを含む Brevo の応答本文が入ることがあるため出さない
						logger.error("Failed to send invite email: status=%s", result.get("status"))
					else:
						logger.info("Invite email sent: message_id=%s", result.get("message_id"))
				except Exception:
					logger.exception("Error while sending invite email")
		except Exception:
			logger.exception("Failed to initialize BrevoClient for invite email")

	return JoinVerifyResponse(
		status="verified",
		message="OTP verified successfully. Discord invite sent.",
		discord_invite_url=discord_invite_url,
		discord_link_token=link_token,
	)


@router.post("/discord", response_model=JoinDiscordResponse)
async def join_with_discord(
	req: JoinDiscordRequest,
	principal: dict = Depends(get_current_principal),
) -> JoinDiscordResponse:
	"""仮入会の申請に Discord アカウントを結び付け、サーバーに追加する（#347）。

	結び付ける Discord ID は、リクエストの値ではなく認証情報から取る。
	先に結び付けるため、サーバーへの追加に失敗しても、招待リンクから参加すれば申請と結び付いたままになる。
	pre-member の付与は、参加時に Bot が行う。
	"""
	discord_id = principal.get("discord_id")
	if not discord_id:
		raise HTTPException(status_code=401, detail="Discord account not linked")
	await enforce_rate_limit(_discord_limiter, discord_id, "join discord")

	if not await asyncio.to_thread(repository.link_discord_account, _hash_link_token(req.link_token), discord_id):
		raise HTTPException(status_code=400, detail="Invalid or expired link token")

	bot_token, guild_id = os.getenv("DISCORD_TOKEN"), os.getenv("DISCORD_GUILD_ID")
	if not bot_token or not guild_id:
		return JoinDiscordResponse(joined=False)
	try:
		await add_guild_member(guild_id, discord_id, req.provider_token, bot_token)
	except Exception as exc:
		logger.warning("Failed to add an applicant to the server (%s)", describe_exception(exc))
		return JoinDiscordResponse(joined=False)
	return JoinDiscordResponse(joined=True)
