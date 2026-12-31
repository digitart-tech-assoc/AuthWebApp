"""役割: 入会申請（Join Requests）およびOTP認証に関する永続化処理"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from app.core.config import JOIN_LINK_TOKEN_EXPIRY_MINUTES, OTP_EXPIRY_MINUTES, OTP_LOCK_TIMEOUT_MS, OTP_MAX_ATTEMPTS
from app.core.exceptions import OTPTooManyAttemptsError, OTPVerificationBusyError
from app.db.connection import _connect, _log_db_access, limit_lock_wait, retry_on_deadlock
from app.db.people_repository import link_verified_request, sync_people
from app.services.join_metadata import (
	COLUMN_KEYS,
	PENDING_APPLICATION_KEY,
	merge_join_metadata,
	split_application,
	to_application,
)
from app.utils.otp import verify_otp_code


def _join_request_dict(row: tuple) -> dict[str, Any]:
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

	同じメールアドレスの申請があるとき（#306）:
	- 未認証（pending / failed）: 申請内容を合わせて更新する（新しい値を優先し、空なら古い値を残す）
	- 認証済み（verified）: 申請内容は変えず、新しい内容を pending_application に置く。
	  認証に成功したときだけ verify_otp が反映する（招待リンクの取り直しのための再申請を受け付ける）
	- それ以外（completed 等）: ValueError

	Returns:
		{"id": "...", "email": "...", "status": "pending", ...}

	Raises:
		ValueError: if email already exists
	"""
	request_id = str(uuid4())
	# 大文字・小文字だけが違うメールを、別の申請にしない（#366）
	email = email.strip().lower()

	# メールアドレス・氏名・metadata（学生番号等）は個人情報のためログに出さない
	_log_db_access("create_join_request", {"form_type": form_type})
	with _connect() as conn:
		with conn.cursor() as cur:
			try:
				# まず既存レコードを確認する（同じメールアドレスの同時の申請・認証と競合しないよう行をロックする）
				cur.execute(
					"SELECT id, status, metadata, student_id, department, src FROM join_requests WHERE lower(email) = %s FOR UPDATE",
					(email,)
				)
				existing = cur.fetchone()
				if existing:
					existing_id, existing_status, existing_metadata, *existing_columns = existing
					if existing_status in ("pending", "failed"):
						# 未認証なら申請内容を合わせて更新し、再利用する
						merged, columns = split_application(
							merge_join_metadata(to_application(existing_metadata, existing_columns), metadata)
						)
						cur.execute(
							"""
							UPDATE join_requests
							SET name = %s, form_type = %s, metadata = %s, student_id = %s, department = %s, src = %s,
								status = 'pending', updated_at = now()
							WHERE id = %s
							RETURNING id, email, name, form_type, status, metadata, created_at, updated_at
							""",
							(
								name,
								form_type,
								json.dumps(merged, ensure_ascii=False),
								*columns,
								existing_id,
							),
						)
					elif existing_status == "verified":
						# 認証済みなら、認証に成功するまで申請内容は変えない（新しい内容は認証後に verify_otp が反映する）
						pending = {"name": name, "form_type": form_type, "metadata": metadata or {}}
						cur.execute(
							"""
							UPDATE join_requests
							SET pending_application = %s, updated_at = now()
							WHERE id = %s
							RETURNING id, email, name, form_type, status, metadata, created_at, updated_at
							""",
							(json.dumps(pending, ensure_ascii=False), existing_id),
						)
					else:
						# completed 等は既存登録として扱いエラーを返す
						raise ValueError(f"Email {email} already registered")
					row = cur.fetchone()
					if row is None:
						raise RuntimeError("Failed to update existing join request")
					conn.commit()
					return _join_request_dict(row)

				# 存在しなければ新規挿入
				rest, columns = split_application(metadata)
				cur.execute(
					"""
					INSERT INTO join_requests (id, email, name, form_type, metadata, student_id, department, src, status)
					VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending')
					RETURNING id, email, name, form_type, status, metadata, created_at, updated_at
					""",
					(request_id, email, name, form_type, json.dumps(rest), *columns),
				)
				row = cur.fetchone()
				if row is None:
					raise RuntimeError("Failed to create join request")
				conn.commit()
				return _join_request_dict(row)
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


def verify_otp(join_request_id: str, code_plain: str, link_token_hash: str | None = None) -> bool:
	"""Verify OTP code against stored hash

	Args:
		join_request_id: join request ID
		code_plain: plaintext 6-digit code entered by user
		link_token_hash: Discord アカウントの結び付けに使うトークンのハッシュ。認証に成功したときだけ保存する（#347）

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
			# 同じトランザクションで申請を認証済みにする（#306）。
			# 認証済みの申請への再申請なら、置いておいた新しい申請内容をここで反映する
			_mark_join_request_verified(cur, join_request_id)
			link_verified_request(cur, join_request_id)
			if link_token_hash is not None:
				cur.execute(
					"UPDATE join_requests SET link_token_hash = %s, link_token_expires_at = %s WHERE id = %s",
					(
						link_token_hash,
						datetime.now(timezone.utc) + timedelta(minutes=JOIN_LINK_TOKEN_EXPIRY_MINUTES),
						join_request_id,
					),
				)
			conn.commit()
			return True


@retry_on_deadlock
def link_discord_account(link_token_hash: str, discord_id: str) -> bool:
	"""結び付け用のトークンを使い、申請に Discord ID を記録する。トークンが無効・期限切れなら False を返す（#347）。

	トークンは 1 回だけ使える。同じ申請がすでに別の Discord ID と結び付いていれば、新しい ID に置き換える
	（そのメールアドレスの持ち主が認証し直したため）。
	"""
	_log_db_access("link_discord_account", {})
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				UPDATE join_requests
				SET discord_id = %s, discord_linked_at = now(), link_token_hash = NULL, link_token_expires_at = NULL,
					updated_at = now()
				WHERE link_token_hash = %s AND link_token_expires_at > now()
				""",
				(discord_id, link_token_hash),
			)
			linked = cur.rowcount > 0
			if linked:
				sync_people(cur, [discord_id])
		conn.commit()
	return linked


def _mark_join_request_verified(cur: Any, join_request_id: str) -> None:
	cur.execute(
		"SELECT metadata, pending_application, student_id, department, src FROM join_requests WHERE id = %s FOR UPDATE",
		(join_request_id,),
	)
	row = cur.fetchone()
	if row is None:
		return
	metadata = row[0] if isinstance(row[0], dict) else {}
	pending = row[1] or metadata.get(PENDING_APPLICATION_KEY)
	# completed（本入会まで済んだ等）は verified に戻さない
	if isinstance(pending, dict):
		merged, columns = split_application(merge_join_metadata(to_application(metadata, row[2:]), pending.get("metadata")))
		cur.execute(
			"""
			UPDATE join_requests
			SET name = %s, form_type = %s, metadata = %s, student_id = %s, department = %s, src = %s,
				pending_application = NULL,
				status = CASE WHEN status = 'completed' THEN status ELSE 'verified' END,
				updated_at = now()
			WHERE id = %s
			""",
			(
				pending.get("name"),
				pending.get("form_type"),
				json.dumps(merged, ensure_ascii=False),
				*columns,
				join_request_id,
			),
		)
	else:
		cur.execute(
			"""
			UPDATE join_requests
			SET status = CASE WHEN status = 'completed' THEN status ELSE 'verified' END, updated_at = now()
			WHERE id = %s
			""",
			(join_request_id,),
		)


def fill_request_columns(cur: Any) -> int:
	"""古いコードが metadata に入れた値を、空の列に移し、変えた行数を返す（#366。#370 で metadata のキーと一緒に消す）。

	マイグレーション（0023）からデプロイまでの間の申請のためのもの。今のコードは、保存するときに metadata のキーを消す。
	"""
	values = {
		key: f"CASE WHEN jsonb_typeof(metadata::jsonb -> '{key}') = 'string' THEN NULLIF(metadata::jsonb ->> '{key}', '') END"
		for key in COLUMN_KEYS
	}
	values[PENDING_APPLICATION_KEY] = (
		f"CASE WHEN jsonb_typeof(metadata::jsonb -> '{PENDING_APPLICATION_KEY}') = 'object' "
		f"THEN (metadata::jsonb -> '{PENDING_APPLICATION_KEY}')::json END"
	)
	cur.execute(
		f"""
		UPDATE join_requests SET {", ".join(f"{key} = COALESCE({key}, {value})" for key, value in values.items())}
		WHERE {" OR ".join(f"({key} IS NULL AND {value} IS NOT NULL)" for key, value in values.items())}
		"""
	)
	return cur.rowcount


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
			return _join_request_dict(row)


def save_member_survey_response(
	profile_id: str | None,
	student_number: str,
	join_request_id: str | None,
	*,
	survey_version: str,
	match_method: str,
	answers: dict[str, Any],
	discord_id: str | None,
) -> dict[str, Any]:
	"""本入会アンケートの回答を member_survey_responses に保存する（#310）。

	回答は設問キーごとの JSONB（answers）に入れ、版（survey_version）で設問の定義を区別する。
	2026 年度の設問ごとの列は使わず、既定値（空配列・NULL）のままにする。
	プロフィールの登録より前に保存されるため、回答者は discord_id の人（person_id）で表す（#366）。
	同じ人が同じ版にもう一度答えたら、新しい回答で上書きする（フォームをやり直すと再送されるため）。
	人のいないアカウントと、サブアカウント（持ち主の回答を上書きしてしまう）の回答は、person_id を NULL にする。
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
					person_id, profile_id, student_number, join_request_id,
					survey_version, match_method, answers,
					created_at, updated_at
				) VALUES (
					(SELECT person_id FROM discord_accounts WHERE discord_id = %s AND account_type <> 'sub'),
					%s, %s, %s, %s, %s, %s, now(), now()
				)
				ON CONFLICT (person_id, survey_version) DO UPDATE SET
					profile_id = EXCLUDED.profile_id, student_number = EXCLUDED.student_number,
					join_request_id = EXCLUDED.join_request_id, match_method = EXCLUDED.match_method,
					answers = EXCLUDED.answers, updated_at = now()
				RETURNING id, created_at
				""",
				(
					discord_id,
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
				WHERE form_type = 'prospective-student' AND department = %s
				""",
				(department,),
			)
			return [{"id": row[0], "name": row[1], "metadata": row[2]} for row in cur.fetchall()]
