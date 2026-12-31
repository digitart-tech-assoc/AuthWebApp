"""役割: 学生登録および学生用OTPに関する永続化処理"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from enum import Enum, auto
from typing import Any, NamedTuple

from psycopg import errors as pg_errors

from app.core.config import OTP_LOCK_TIMEOUT_MS, OTP_MAX_ATTEMPTS
from app.core.exceptions import (
	OTPTooManyAttemptsError,
	OTPVerificationBusyError,
	RegistrationNotEligibleError,
	StudentEmailNotVerifiedError,
	StudentNumberBeforeEntranceError,
	StudentNumberTakenError,
)
from app.core.grade import calculate_grade, is_before_entrance
from app.core.profile_roles import RolePlan, department_role_plan, grade_role_key, grade_role_plan
from app.db.audit_repository import AuditContext, insert_audit_logs
from app.db.connection import _connect, _log_db_access, limit_lock_wait, retry_on_deadlock
from app.db.guild_repository import member_roles_audit_logs
from app.db.membership_assignment_repository import has_joined_type, lock_memberships
from app.db.membership_history import SOURCE_REGISTRATION
from app.db.people_repository import has_active_payment, sync_people
from app.db.profile_role_repository import apply_role_plans, fetch_department_roles, fetch_grade_roles, is_obog
from app.utils.otp import verify_otp_code

logger = logging.getLogger(__name__)

# 入会資格がない理由（RegistrationNotEligibleError の固定文言。403 の detail になる）
NOT_ELIGIBLE_NOT_PRE_MEMBER = "入会予定者リストに登録されていません"
NOT_ELIGIBLE_NOT_PAID = "入会費の支払いが確認できません"
NOT_ELIGIBLE_ALREADY_MEMBER = "すでに会員として登録されているため、入会登録はできません"
NOT_ELIGIBLE_SUB_USER = "サブアカウントは学生プロフィールを登録できません"

# 大学メールを認証していない理由（StudentEmailNotVerifiedError の固定文言。400 の detail になる）
OTP_NOT_VERIFIED = "OTP verification required"
OTP_EMAIL_MISMATCH = "認証したメールアドレスと学生番号が一致しません"


# 学生番号の一意制約（大文字・小文字を区別しない。Alembic 0023）
_STUDENT_NUMBER_INDEX = "uq_student_profiles_student_number"


@contextmanager
def _reject_taken_student_number() -> Iterator[None]:
	"""学生番号の一意制約に違反したら、StudentNumberTakenError を送出する。"""
	try:
		yield
	except pg_errors.UniqueViolation as e:
		if e.diag.constraint_name != _STUDENT_NUMBER_INDEX:
			raise
		# 元の例外の文には学生番号が入るため、つなげない
		raise StudentNumberTakenError() from None


class PromotionResult(NamedTuple):
	"""upsert_student_profile_and_promote の結果。promoted は pre_member から member に変わったか。grade は保存後の学年。

	role_plans は、割当を合わせたロール（コミット後に Discord にも反映する）。
	"""

	profile_id: str
	promoted: bool
	grade: int | None = None
	role_plans: tuple[RolePlan, ...] = ()


class OTPVerificationResult(Enum):
	VERIFIED = auto()
	ALREADY_VERIFIED = auto()
	INVALID = auto()


def is_paid_invitation(discord_id: str) -> bool:
	"""入会費を支払い済みか（取り消した支払いは数えない）"""
	try:
		with _connect() as conn:
			with conn.cursor() as cur:
				return has_active_payment(cur, discord_id)
	except Exception as e:
		logger.warning("is_paid_invitation query failed: %s", e)
		return False


def get_student_profile(discord_id: str) -> dict[str, Any] | None:
	"""既存の学生プロフィール取得"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				SELECT id, student_number, name, furigana, department, gender, phone, email_aoyama, grade
				FROM student_profiles
				WHERE discord_id = %s
				""",
				(discord_id,),
			)
			row = cur.fetchone()
			if row is None:
				return None
			return {
				"id": row[0],
				"student_number": row[1],
				"name": row[2],
				"furigana": row[3],
				"department": row[4],
				"gender": row[5],
				"phone": row[6],
				"email_aoyama": row[7],
				"grade": row[8],
			}


def create_otp_record(
	otp_id: str,
	discord_id: str,
	email_aoyama: str,
	code_hash: str,
	otp_expires_at: datetime,
) -> None:
	"""新しい学生OTPレコードを作成（ハッシュ化済みコードを保存）"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				INSERT INTO otp_records (id, discord_id, email_aoyama, code, expires_at)
				VALUES (%s, %s, %s, %s, %s)
				""",
				(otp_id, discord_id, email_aoyama, code_hash, otp_expires_at),
			)
			conn.commit()


def get_latest_verified_otp(discord_id: str) -> dict[str, Any] | None:
	"""プロフィール保存時のOTP検証チェック用"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				SELECT id, verified, verified_at, expires_at
				FROM otp_records
				WHERE discord_id = %s
				ORDER BY created_at DESC
				LIMIT 1
				""",
				(discord_id,),
			)
			row = cur.fetchone()
			if row is None:
				return None
			return {
				"id": row[0],
				"verified": row[1],
				"verified_at": row[2],
				"expires_at": row[3],
			}


def _is_member_changing_email(cur: Any, discord_id: str, email_aoyama: str) -> bool:
	"""会員（member）で、保存すると大学メールの宛先が変わるか"""
	cur.execute(
		"""
		SELECT 1 FROM student_profiles p
		JOIN user_memberships m ON m.discord_id = p.discord_id AND m.membership_type = 'member'
		WHERE p.discord_id = %s AND p.email_aoyama IS DISTINCT FROM %s
		""",
		(discord_id, email_aoyama),
	)
	return cur.fetchone() is not None


def _ensure_email_verified(cur: Any, discord_id: str, email_aoyama: str) -> None:
	"""最新の OTP が認証済みで、宛先が email_aoyama と一致することを確認する。満たさなければ StudentEmailNotVerifiedError。

	学生番号の表記が違っても同じ宛先になる場合があるため、メールアドレスどうしを比べる（#360）。
	"""
	cur.execute(
		"""
		SELECT verified, email_aoyama FROM otp_records
		WHERE discord_id = %s
		ORDER BY created_at DESC
		LIMIT 1
		""",
		(discord_id,),
	)
	otp = cur.fetchone()
	if otp is None or not otp[0]:
		raise StudentEmailNotVerifiedError(OTP_NOT_VERIFIED)
	if otp[1] != email_aoyama:
		raise StudentEmailNotVerifiedError(OTP_EMAIL_MISMATCH)


@retry_on_deadlock
def upsert_student_profile_and_promote(
	profile_id: str,
	discord_id: str,
	student_number: str,
	name: str,
	furigana: str,
	department: str,
	gender: str,
	phone: str,
	email_aoyama: str,
	member_role_ids: list[str],
	require_eligibility: bool = True,
	audit: AuditContext | None = None,
	pre_member_role_id: str | None = None,
	*,
	sub_user_role_ids: list[str],
	grade: int | None = None,
	grade_specified: bool = False,
	unmanageable_role_ids: frozenset[str] = frozenset(),
) -> PromotionResult:
	"""学生プロフィールを保存し、pre_memberからmemberへ昇格する。

	require_eligibility が True の場合、同一トランザクション内で入会資格
	（pre_member かつ支払い済み、かつ member / sub垢 / OB/OG ではない）を確認し、
	満たさなければ RegistrationNotEligibleError を送出してロールバックする。
	sub垢 は、sub_user の行または sub_user_role_ids の割当で判断する（/members/member/add と同じ。#264）。
	sub_user_role_ids は、渡し忘れでこの確認が抜けないよう、デフォルト値のないキーワード引数にしている
	（SUB_USER_ROLE_IDS が未設定なら空のリストを渡し、割当の確認を省く）。
	確認の前に lock_memberships を取り、種別を変えるほかの経路（管理画面の保存など）と直列化する。

	新規入会（require_eligibility が True）で pre_member の行を member に変えたときだけ、
	同じトランザクションでロールの割当を変える（#251）。member ロールの割当を追加し、pre-member ロールの割当を外す。
	登録済みの会員（require_eligibility が False）のプロフィール更新では、種別も割当も変えず、ロックも取らない。
	ただし sub_user の行がある人は、本アカウントと学生情報が重複しないよう RegistrationNotEligibleError で拒否する（#341）。
	app_role は admin / member が優先されるため、行で判定する。

	新規入会では、最新の OTP が認証済みで、その宛先が email_aoyama と一致することも確認し、
	満たさなければ StudentEmailNotVerifiedError を送出してロールバックする（#360）。
	登録済みの会員（member）が別の学生番号に変えるときも、同じように確認する（#359）。
	登録済みの人が、入学年度がまだ始まっていない学生番号に変えるときは、学年を計算できないため、
	StudentNumberBeforeEntranceError を送出して保存しない（#359）。
	ほかの人が登録している学生番号なら、StudentNumberTakenError を送出して保存しない（#366）。
	それ以外の更新では OTP を確認しないため、email_verified を TRUE にはしない。
	メールアドレスが同じなら email_verified と email_verified_at を保ち、変わるなら未認証に戻す。

	grade_specified が True なら、本人が選んだ grade（None は空欄）を保存する（#350）。
	False なら、新規入会のとき・初めて保存するとき・学生番号が変わるときだけ学生番号から計算し、それ以外は今の学年を保つ。

	新規入会のとき・初めて保存するとき・学部学科が変わるときは、学部学科のロールの割当も同じトランザクションで合わせる（#351）。
	学年のロールも、課程か学年が変わるときに同じように合わせる（#352。学年が空欄なら変えない。OB/OG なら空欄でも外す）。
	それ以外の保存では、管理者が変えたロールを戻さないよう、割当に触れない。
	unmanageable_role_ids（Bot が操作できないロール）は、学部学科・学年のロールの付け外しの対象から除く（#418）。

	デッドロックで失敗した場合は、1 回だけ呼び直す（retry_on_deadlock。#264）。
	"""
	with _connect() as conn:
		with conn.cursor() as cur:
			if require_eligibility:
				# 種別の行・割当に触れる前に、種別を変える全経路で共通のロックを取る（#264）
				lock_memberships(cur)

				# コミットまで pre_member / 支払情報の削除・変更をブロックする
				cur.execute(
					"""
					SELECT 1 FROM user_memberships
					WHERE discord_id = %s AND membership_type = 'pre_member'
					FOR UPDATE
					""",
					(discord_id,),
				)
				if cur.fetchone() is None:
					raise RegistrationNotEligibleError(NOT_ELIGIBLE_NOT_PRE_MEMBER)

				if not has_active_payment(cur, discord_id, lock=True):
					raise RegistrationNotEligibleError(NOT_ELIGIBLE_NOT_PAID)

				# 新規入会かどうかはトランザクションの外（認証時の app_role）で判断しているため、
				# member / sub垢 / OB/OG の人がこの経路に入っても、2 つの種別を持つ状態にしない（#264・#368）
				if has_joined_type(cur, discord_id, sub_user_role_ids):
					raise RegistrationNotEligibleError(NOT_ELIGIBLE_ALREADY_MEMBER)

				_ensure_email_verified(cur, discord_id, email_aoyama)
			else:
				cur.execute(
					"SELECT 1 FROM user_memberships WHERE discord_id = %s AND membership_type = 'sub_user'",
					(discord_id,),
				)
				if cur.fetchone() is not None:
					raise RegistrationNotEligibleError(NOT_ELIGIBLE_SUB_USER)

			# 既存プロフィールを確認。学年を送らない保存では読んだ学年を書き戻すため、
			# 同時に設定された学年（set_student_grades など）を古い値に戻さないよう、行をロックして読む
			cur.execute(
				"SELECT id, student_number, grade, department FROM student_profiles WHERE discord_id = %s FOR UPDATE",
				(discord_id,),
			)
			existing = cur.fetchone()

			number_changed = existing is not None and existing[1].upper() != student_number.upper()
			# 認証コードを送る前に知らせるため、OTP の確認より先に止める
			if not require_eligibility and number_changed and is_before_entrance(student_number):
				raise StudentNumberBeforeEntranceError()

			# 会員が別の学生番号に変えるときも、新しい大学メールの認証を必須にする（#359）。
			# 大学メールを使えなくなった OB/OG などは対象にしない
			email_confirmed = require_eligibility
			if (
				not require_eligibility
				and number_changed
				and _is_member_changing_email(cur, discord_id, email_aoyama)
			):
				_ensure_email_verified(cur, discord_id, email_aoyama)
				email_confirmed = True

			if grade_specified:
				saved_grade = grade
			elif require_eligibility or existing is None or number_changed:
				saved_grade = calculate_grade(student_number)
			else:
				saved_grade = existing[2]

			with _reject_taken_student_number():
				if existing:
					cur.execute(
						"""
						UPDATE student_profiles
						SET student_number = %s, name = %s, furigana = %s, department = %s,
							gender = %s, phone = %s, email_aoyama = %s, grade = %s,
							email_verified = CASE
								WHEN %s THEN TRUE WHEN email_aoyama = %s THEN email_verified ELSE FALSE END,
							email_verified_at = CASE
								WHEN %s THEN now() WHEN email_aoyama = %s THEN email_verified_at ELSE NULL END,
							profile_submitted_at = now(), updated_at = now()
						WHERE discord_id = %s
						""",
						(
							student_number, name, furigana, department,
							gender, phone, email_aoyama, saved_grade,
							# SET の右辺の email_aoyama は更新前の値。email_confirmed なら上で OTP を確認済み
							email_confirmed, email_aoyama,
							email_confirmed, email_aoyama,
							discord_id,
						),
					)
					final_profile_id = existing[0]
				else:
					cur.execute(
						"""
						INSERT INTO student_profiles
						(id, discord_id, student_number, name, furigana, department, gender, phone,
						 email_aoyama, grade, email_verified, email_verified_at, profile_submitted_at)
						VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
							CASE WHEN %s THEN now() END, now())
						""",
						(
							profile_id, discord_id, student_number, name, furigana,
							department, gender, phone, email_aoyama, saved_grade,
							require_eligibility, require_eligibility,
						),
					)
					final_profile_id = profile_id

			# ロール変更：pre_memberからmemberへ。
			# 新規入会（require_eligibility）のときだけ行う。登録済みの会員（obog など）に
			# pre_member の行が残っていても、プロフィール更新で member にはしない（#251）。
			# member の行がすでにある場合に主キーが衝突しないよう、UPDATE ではなく DELETE と INSERT で変える
			promoted = False
			if require_eligibility:
				cur.execute(
					"""
					DELETE FROM user_memberships
					WHERE discord_id = %s AND membership_type = 'pre_member'
					RETURNING assigned_by
					""",
					(discord_id,),
				)
				pre_member_row = cur.fetchone()
				promoted = pre_member_row is not None
				if promoted:
					cur.execute(
						"""
						INSERT INTO user_memberships (discord_id, membership_type, assigned_by, assigned_at, created_at)
						VALUES (%s, 'member', %s, now(), now())
						ON CONFLICT (discord_id, membership_type) DO NOTHING
						""",
						(discord_id, pre_member_row[0]),
					)

			if promoted:
				added_role_ids: list[str] = []
				for role_id in member_role_ids:
					cur.execute(
						"""
						INSERT INTO role_member_assignments (role_id, user_id)
						VALUES (%s, %s)
						ON CONFLICT DO NOTHING
						""",
						(role_id, discord_id),
					)
					if cur.rowcount > 0:
						added_role_ids.append(role_id)
				removed_role_ids: list[str] = []
				if pre_member_role_id:
					cur.execute(
						"DELETE FROM role_member_assignments WHERE role_id = %s AND user_id = %s",
						(pre_member_role_id, discord_id),
					)
					if cur.rowcount > 0:
						removed_role_ids.append(pre_member_role_id)
				insert_audit_logs(cur, audit, member_roles_audit_logs(discord_id, added_role_ids, removed_role_ids))

			role_plans: list[RolePlan] = []
			if require_eligibility or existing is None or existing[3] != department:
				department_plan = department_role_plan(department, fetch_department_roles(cur, unmanageable_role_ids))
				if department_plan is not None:
					role_plans.append(department_plan)
			if (
				require_eligibility or existing is None
				or grade_role_key(existing[1], existing[2]) != grade_role_key(student_number, saved_grade)
			):
				grade_plan = grade_role_plan(
					student_number, saved_grade, fetch_grade_roles(cur, unmanageable_role_ids),
					is_obog=is_obog(cur, discord_id),
				)
				if grade_plan is not None:
					role_plans.append(grade_plan)
			apply_role_plans(cur, discord_id, role_plans, audit)
			sync_people(cur, [discord_id], source=SOURCE_REGISTRATION)

			conn.commit()
			return PromotionResult(final_profile_id, promoted, saved_grade, tuple(role_plans))


def verify_otp_transactional(discord_id: str, code_plain: str) -> OTPVerificationResult:
	"""トランザクション内でOTPを取得・ロックし、ハッシュ検証と試行回数更新を行う"""
	with _connect() as conn:
		with conn.cursor() as cur:
			# 並行リクエストがロック待ちのままコネクションを握り続けないよう、待ち時間に上限を設ける
			with limit_lock_wait(cur, OTP_LOCK_TIMEOUT_MS, OTPVerificationBusyError):
				cur.execute(
					"""
					SELECT id, code, attempt_count, expires_at, verified
					FROM otp_records
					WHERE discord_id = %s
					ORDER BY created_at DESC
					LIMIT 1
					FOR UPDATE
					""",
					(discord_id,),
				)
			row = cur.fetchone()
			if row is None:
				raise ValueError("No OTP found. Please request a new one.")
			
			otp_id, code_hash, attempt_count, expires_at, verified = row
			
			if verified:
				return OTPVerificationResult.ALREADY_VERIFIED
			
			if attempt_count >= OTP_MAX_ATTEMPTS:
				raise OTPTooManyAttemptsError("Too many attempts. Please request a new OTP.")
				
			# Normalize expires_at to timezone-aware UTC if needed, then check expiry
			if getattr(expires_at, 'tzinfo', None) is None:
				expires_at = expires_at.replace(tzinfo=timezone.utc)
				
			if datetime.now(timezone.utc) > expires_at:
				raise ValueError("OTP has expired. Please request a new one.")
				
			# Verify code
			if not verify_otp_code(code_plain, code_hash):
				new_attempt_count = attempt_count + 1
				if new_attempt_count >= OTP_MAX_ATTEMPTS:
					cur.execute(
						"""
						UPDATE otp_records 
						SET attempt_count = %s, expires_at = now()
						WHERE id = %s
						""",
						(new_attempt_count, otp_id)
					)
				else:
					cur.execute(
						"UPDATE otp_records SET attempt_count = %s WHERE id = %s",
						(new_attempt_count, otp_id)
					)
				conn.commit()
				return OTPVerificationResult.INVALID
				
			cur.execute(
				"UPDATE otp_records SET verified = TRUE, verified_at = now() WHERE id = %s",
				(otp_id,)
			)
			conn.commit()
			return OTPVerificationResult.VERIFIED
