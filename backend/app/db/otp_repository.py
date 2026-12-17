"""役割: 入会申請（Join Requests）およびOTP認証に関する永続化処理"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from app.core.config import OTP_EXPIRY_MINUTES, OTP_LOCK_TIMEOUT_MS, OTP_MAX_ATTEMPTS
from app.core.exceptions import OTPTooManyAttemptsError, OTPVerificationBusyError
from app.db.connection import _connect, _log_db_access, limit_lock_wait
from app.utils.otp import verify_otp_code


def create_join_request(
	email: str,
	name: str,
	form_type: str,
	metadata: dict | None = None,
) -> dict[str, Any]:
	"""Create a join request entry

	Args:
		email: applicant email
		name: applicant name
		form_type: "prospective-student" or "contact"
		metadata: form-specific data (year, etc.)

	Returns:
		{"id": "...", "email": "...", "status": "pending", ...}

	Raises:
		ValueError: if email already exists
	"""
	request_id = str(uuid4())

	# メールアドレス・氏名・metadata（学生番号等）は個人情報のためログに出さない
	_log_db_access("create_join_request", {"form_type": form_type})
	with _connect() as conn:
		with conn.cursor() as cur:
			try:
				# まず既存レコードを確認する
				cur.execute(
					"SELECT id, status, name, form_type, metadata, created_at, updated_at FROM join_requests WHERE email = %s",
					(email,)
				)
				existing = cur.fetchone()
				if existing:
					existing_id, existing_status = existing[0], existing[1]
					# pending/failed の場合は既存レコードを更新して再利用する
					if existing_status in ("pending", "failed"):
						cur.execute(
							"""
							UPDATE join_requests
							SET name = %s, form_type = %s, metadata = %s, status = 'pending', updated_at = now()
							WHERE id = %s
							RETURNING id, email, name, form_type, status, metadata, created_at, updated_at
							""",
							(name, form_type, json.dumps(metadata or {}), existing_id),
						)
						row = cur.fetchone()
						if row is None:
							raise RuntimeError("Failed to update existing join request")
						conn.commit()
						return {
							"id": row[0],
							"email": row[1],
							"name": row[2],
							"form_type": row[3],
							"status": row[4],
							"metadata": row[5],
							"created_at": row[6].isoformat() if row[6] else None,
							"updated_at": row[7].isoformat() if row[7] else None,
						}
					# verified/completed 等は既存登録として扱いエラーを返す
					raise ValueError(f"Email {email} already registered")

				# 存在しなければ新規挿入
				cur.execute(
					"""
					INSERT INTO join_requests (id, email, name, form_type, metadata, status)
					VALUES (%s, %s, %s, %s, %s, 'pending')
					RETURNING id, email, name, form_type, status, metadata, created_at, updated_at
					""",
					(request_id, email, name, form_type, json.dumps(metadata or {})),
				)
				row = cur.fetchone()
				if row is None:
					raise RuntimeError("Failed to create join request")
				conn.commit()
				return {
					"id": row[0],
					"email": row[1],
					"name": row[2],
					"form_type": row[3],
					"status": row[4],
					"metadata": row[5],
					"created_at": row[6].isoformat() if row[6] else None,
					"updated_at": row[7].isoformat() if row[7] else None,
				}
			except Exception as e:
				conn.rollback()
				if "unique" in str(e).lower():
					raise ValueError(f"Email {email} already registered") from e
				raise


def create_otp_code(
	join_request_id: str,
	code_hash: str,
	expires_in_minutes: int = OTP_EXPIRY_MINUTES,
) -> dict[str, Any]:
	"""Create an OTP code entry

	Args:
		join_request_id: FK to join_requests.id
		code_hash: bcrypt hash of OTP
		expires_in_minutes: OTP validity (default 15)

	Returns:
		{"id": "...", "join_request_id": "...", "expires_at": ...}
	"""
	otp_id = str(uuid4())
	# Use timezone-aware UTC datetime for expires_at
	expires_at = datetime.now(timezone.utc) + timedelta(minutes=expires_in_minutes)

	with _connect() as conn:
		with conn.cursor() as cur:
			_log_db_access("create_otp_code", {"join_request_id": join_request_id, "otp_id": otp_id, "expires_in_minutes": expires_in_minutes})
			cur.execute(
				"""
				INSERT INTO otp_codes (id, join_request_id, code_hash, expires_at)
				VALUES (%s, %s, %s, %s)
				RETURNING id, join_request_id, expires_at, created_at
				""",
				(otp_id, join_request_id, code_hash, expires_at),
			)
			row = cur.fetchone()
			conn.commit()
			return {
				"id": row[0],
				"join_request_id": row[1],
				"expires_at": row[2].isoformat() if row[2] else None,
				"created_at": row[3].isoformat() if row[3] else None,
			}


def verify_otp(join_request_id: str, code_plain: str) -> bool:
	"""Verify OTP code against stored hash

	Args:
		join_request_id: join request ID
		code_plain: plaintext 6-digit code entered by user

	Returns:
		True if valid and not expired/max attempts exceeded

	Raises:
		ValueError: if expired or max attempts exceeded
	"""
	with _connect() as conn:
		with conn.cursor() as cur:
			# 入力されたコードは一部でもログに出さない（総当たりの手がかりになるため）
			_log_db_access("verify_otp_attempt", {"join_request_id": join_request_id})
			# Get latest unverified OTP for this join request with FOR UPDATE to prevent race conditions
			# 並行リクエストがロック待ちのままコネクションを握り続けないよう、待ち時間に上限を設ける
			with limit_lock_wait(cur, OTP_LOCK_TIMEOUT_MS, OTPVerificationBusyError):
				cur.execute(
					"""
					SELECT id, code_hash, expires_at, attempt_count, verified_at
					FROM otp_codes
					WHERE join_request_id = %s AND verified_at IS NULL
					ORDER BY created_at DESC
					LIMIT 1
					FOR UPDATE
					""",
					(join_request_id,),
				)
			row = cur.fetchone()
			if row is None:
				raise ValueError("No active OTP found")

			otp_id, code_hash, expires_at, attempt_count, verified_at = row

			# Check max attempts
			if attempt_count >= OTP_MAX_ATTEMPTS:
				raise OTPTooManyAttemptsError("Maximum OTP attempts exceeded")

			# Normalize expires_at to timezone-aware UTC if needed, then check expiry
			if getattr(expires_at, 'tzinfo', None) is None:
				expires_at = expires_at.replace(tzinfo=timezone.utc)

			if datetime.now(timezone.utc) > expires_at:
				raise ValueError("OTP has expired")

			# Check code
			if not verify_otp_code(code_plain, code_hash):
				# Increment attempt count and revoke if limit exceeded
				new_attempt_count = attempt_count + 1
				if new_attempt_count >= OTP_MAX_ATTEMPTS:
					cur.execute(
						"""
						UPDATE otp_codes 
						SET attempt_count = %s, expires_at = now()
						WHERE id = %s
						""",
						(new_attempt_count, otp_id),
					)
				else:
					cur.execute(
						"""
						UPDATE otp_codes SET attempt_count = %s
						WHERE id = %s
						""",
						(new_attempt_count, otp_id),
					)
				conn.commit()
				raise ValueError("Invalid OTP code")

			# Mark as verified
			cur.execute(
				"""
				UPDATE otp_codes SET verified_at = now()
				WHERE id = %s
				RETURNING id
				""",
				(otp_id,),
			)
			conn.commit()
			return True


def get_join_request(join_request_id: str) -> dict[str, Any] | None:
	"""Get join request by ID"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				SELECT id, email, name, form_type, status, metadata, created_at, updated_at
				FROM join_requests
				WHERE id = %s
				""",
				(join_request_id,),
			)
			row = cur.fetchone()
			if row is None:
				return None
			return {
				"id": row[0],
				"email": row[1],
				"name": row[2],
				"form_type": row[3],
				"status": row[4],
				"metadata": row[5],
				"created_at": row[6].isoformat() if row[6] else None,
				"updated_at": row[7].isoformat() if row[7] else None,
			}


def save_member_survey_response(
	profile_id: str | None,
	student_number: str,
	join_request_id: str | None,
	*,
	survey_version: str,
	match_method: str,
	answers: dict[str, Any],
) -> dict[str, Any]:
	"""本入会アンケートの回答を member_survey_responses に保存する（#310）。

	回答は設問キーごとの JSONB（answers）に入れ、版（survey_version）で設問の定義を区別する。
	2026 年度の設問ごとの列は使わず、既定値（空配列・NULL）のままにする。
	Returns the newly created record metadata.
	"""
	_log_db_access(
		"save_member_survey_response",
		{"profile_id": profile_id, "join_request_id": join_request_id, "match_method": match_method},
	)
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				INSERT INTO member_survey_responses (
					profile_id, student_number, join_request_id,
					survey_version, match_method, answers,
					created_at, updated_at
				) VALUES (%s, %s, %s, %s, %s, %s, now(), now())
				RETURNING id, created_at
				""",
				(
					profile_id,
					student_number,
					join_request_id,
					survey_version,
					match_method,
					json.dumps(answers, ensure_ascii=False),
				),
			)
			row = cur.fetchone()
			conn.commit()
			return {"id": row[0], "created_at": row[1].isoformat() if row[1] else None}


def find_join_request_by_email(email: str) -> dict[str, Any] | None:
	"""メールアドレス（大文字・小文字を区別しない）が一致する仮入会の申請の id と metadata を返す（#310 の照合用）"""
	# メールアドレスは個人情報のためログに出さない
	_log_db_access("find_join_request_by_email", {})
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				SELECT id, metadata FROM join_requests
				WHERE lower(email) = lower(%s)
				ORDER BY created_at DESC
				LIMIT 1
				""",
				(email,),
			)
			row = cur.fetchone()
			if not row:
				return None
			return {"id": row[0], "metadata": row[1]}


def find_prospective_join_requests_by_department(department: str) -> list[dict[str, Any]]:
	"""学部学科が一致する入学予定者の仮入会の申請の id・氏名・metadata を返す（#310 の照合用。氏名の比較は呼び出し側で行う）"""
	# 学部学科・氏名は個人に結びつくためログに出さない
	_log_db_access("find_prospective_join_requests_by_department", {})
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				SELECT id, name, metadata FROM join_requests
				WHERE form_type = 'prospective-student' AND metadata->>'department' = %s
				""",
				(department,),
			)
			return [{"id": row[0], "name": row[1], "metadata": row[2]} for row in cur.fetchall()]
