"""役割: メールの認証コード（email_verifications）の発行と検証。仮入会と本入会で共通（#367）

どの関数も呼び出し元のトランザクションで動き、確定はしない。
対象は、仮入会なら申請（join_request_id）、本入会と学生番号の変更ならアカウントの人（person_id）。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from enum import Enum, auto
from typing import Any

from app.core.config import OTP_LOCK_TIMEOUT_MS, OTP_MAX_ATTEMPTS
from app.core.exceptions import OTPTooManyAttemptsError, OTPVerificationBusyError
from app.db.connection import limit_lock_wait
from app.db.people_repository import ensure_person
from app.utils.otp import verify_otp_code

_OF_ACCOUNT = "person_id = (SELECT person_id FROM discord_accounts WHERE discord_id = %s)"


class OTPVerificationResult(Enum):
	VERIFIED = auto()
	ALREADY_VERIFIED = auto()
	INVALID = auto()


def issue_request_code(cur: Any, join_request_id: str, code_hash: str, expires_in_minutes: int) -> Any:
	"""申請のメールアドレスに送るコードを保存し、行の ID を返す。"""
	cur.execute("SELECT email FROM join_requests WHERE id = %s", (join_request_id,))
	return _issue(cur, "join_request_id", join_request_id, cur.fetchone()[0], code_hash, expires_in_minutes)


def issue_account_code(cur: Any, discord_id: str, email: str, code_hash: str, expires_in_minutes: int) -> Any:
	"""アカウントの人が email を認証するためのコードを保存し、行の ID を返す。人がいなければ作る。"""
	return _issue(cur, "person_id", ensure_person(cur, discord_id), email, code_hash, expires_in_minutes)


def _issue(cur: Any, column: str, target: Any, email: str, code_hash: str, expires_in_minutes: int) -> Any:
	cur.execute(
		f"INSERT INTO email_verifications ({column}, email, code_hash, expires_at) VALUES (%s, %s, %s, %s) RETURNING id",
		(target, email, code_hash, datetime.now(timezone.utc) + timedelta(minutes=expires_in_minutes)),
	)
	return cur.fetchone()[0]


def verify_request_code(cur: Any, join_request_id: str, code_plain: str) -> OTPVerificationResult:
	"""申請の、まだ認証に使っていない最新のコードを検証する。"""
	return _verify(cur, "join_request_id = %s AND verified_at IS NULL", join_request_id, code_plain)


def verify_account_code(cur: Any, discord_id: str, code_plain: str) -> OTPVerificationResult:
	"""アカウントの人の最新のコードを検証する。認証済みなら ALREADY_VERIFIED を返す。"""
	return _verify(cur, _OF_ACCOUNT, discord_id, code_plain)


def _verify(cur: Any, condition: str, target: str, code_plain: str) -> OTPVerificationResult:
	"""最新のコードをロックして検証し、結果を行に書く。INVALID でも試行回数が増えるため、呼び出し元は必ず確定する。

	コードがない・期限切れなら ValueError、試行回数の上限なら OTPTooManyAttemptsError、
	同じコードの検証が並行していれば OTPVerificationBusyError を送出する。
	"""
	# 並行リクエストがロック待ちのままコネクションを握り続けないよう、待ち時間に上限を設ける
	with limit_lock_wait(cur, OTP_LOCK_TIMEOUT_MS, OTPVerificationBusyError):
		cur.execute(
			f"""
			SELECT id, code_hash, expires_at, attempt_count, verified_at
			FROM email_verifications
			WHERE {condition}
			ORDER BY created_at DESC
			LIMIT 1
			FOR UPDATE
			""",
			(target,),
		)
	row = cur.fetchone()
	if row is None:
		raise ValueError("No active OTP found")
	verification_id, code_hash, expires_at, attempt_count, verified_at = row

	if verified_at is not None:
		return OTPVerificationResult.ALREADY_VERIFIED
	if attempt_count >= OTP_MAX_ATTEMPTS:
		raise OTPTooManyAttemptsError("Maximum OTP attempts exceeded")
	if datetime.now(timezone.utc) > expires_at:
		raise ValueError("OTP has expired")

	if not verify_otp_code(code_plain, code_hash):
		# 上限に達したら、その時点で失効させる
		cur.execute(
			"""
			UPDATE email_verifications
			SET attempt_count = attempt_count + 1,
				expires_at = CASE WHEN attempt_count + 1 >= %s THEN now() ELSE expires_at END
			WHERE id = %s
			""",
			(OTP_MAX_ATTEMPTS, verification_id),
		)
		return OTPVerificationResult.INVALID

	cur.execute("UPDATE email_verifications SET verified_at = now() WHERE id = %s", (verification_id,))
	return OTPVerificationResult.VERIFIED


def fetch_latest_of_account(cur: Any, discord_id: str) -> tuple[bool, str] | None:
	"""アカウントの人の最新のコードの (認証済みか, 宛先)。コードがなければ None。"""
	cur.execute(
		f"""
		SELECT verified_at IS NOT NULL, email FROM email_verifications
		WHERE {_OF_ACCOUNT}
		ORDER BY created_at DESC
		LIMIT 1
		""",
		(discord_id,),
	)
	return cur.fetchone()
