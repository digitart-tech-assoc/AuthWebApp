"""メールの認証コード（email_verifications。#367）を、実際の PostgreSQL で確かめるテスト

MIGRATION_TEST_DATABASE_URL があるときだけ実行する（test_schema_from_alembic.py と同じ）。
仮入会（申請）と本入会（人）の両方の経路で、期限・試行回数・ロック待ちの扱いが同じになることを確かめる。
"""

import os
from collections.abc import Callable
from typing import NamedTuple

import psycopg
import pytest

from app.core.exceptions import OTPTooManyAttemptsError, OTPVerificationBusyError, StudentEmailNotVerifiedError
from app.db import email_verification_repository
from app.db.membership_repository import register_pre_member
from app.db.otp_repository import create_join_request, create_otp_code, verify_otp
from app.db.payment_repository import register_paid_invitation
from app.db.student_repository import (
	OTP_EMAIL_MISMATCH,
	OTP_NOT_VERIFIED,
	OTPVerificationResult,
	create_otp_record,
	get_latest_verified_otp,
	upsert_student_profile_and_promote,
	verify_otp_transactional,
)
from app.db.sub_account_repository import create_invite, register_sub_account
from app.utils.otp import hash_otp_code
from tests.test_people import AUDIT, MEMBER, PRE, SUB, db, head_url  # noqa: F401  （フィクスチャを含む）
from tests.test_schema_from_alembic import _alembic, _query, _temporary_db

pytestmark = pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="MIGRATION_TEST_DATABASE_URL が未設定")

MAIL = "a5826001@aoyama.ac.jp"
OTHER_MAIL = "a5826002@aoyama.ac.jp"
ATTEMPTS = "SELECT attempt_count, expires_at <= now(), verified_at IS NOT NULL FROM email_verifications ORDER BY created_at"


class Flow(NamedTuple):
	issue: Callable[[str], None]
	verify: Callable[[str], bool]  # 一致しなければ False


@pytest.fixture(params=["join", "student"])
def flow(request, db):  # noqa: F811
	if request.param == "join":
		request_id = create_join_request(MAIL, "見本", "aoyama-student", {})["id"]

		def verify(code):
			try:
				return verify_otp(request_id, code)
			except OTPTooManyAttemptsError:
				raise
			except ValueError as e:
				if str(e) == "Invalid OTP code":
					return False
				raise

		return Flow(lambda code: create_otp_code(request_id, hash_otp_code(code), 15), verify)
	register_pre_member("1", "P")
	return Flow(
		lambda code: create_otp_record("1", MAIL, hash_otp_code(code), 10),
		lambda code: verify_otp_transactional("1", code) is OTPVerificationResult.VERIFIED,
	)


def test_correct_code_is_verified(db, flow):  # noqa: F811
	flow.issue("123456")
	assert flow.verify("000000") is False
	assert flow.verify("123456") is True
	assert _query(db, ATTEMPTS) == [(1, False, True)]
	(email, code_hash), = _query(db, "SELECT email, code_hash FROM email_verifications")
	assert email == MAIL and "123456" not in code_hash


def test_code_expires_after_max_attempts(db, flow):  # noqa: F811
	flow.issue("123456")
	for i in range(5):
		assert _query(db, ATTEMPTS) == [(i, False, False)]
		assert flow.verify("000000") is False
	assert _query(db, ATTEMPTS) == [(5, True, False)]
	with pytest.raises(OTPTooManyAttemptsError):
		flow.verify("123456")
	# 新しいコードなら、また認証できる
	flow.issue("654321")
	assert flow.verify("654321") is True


def test_missing_expired_and_old_codes_are_rejected(db, flow):  # noqa: F811
	with pytest.raises(ValueError, match="No active OTP found"):
		flow.verify("123456")
	flow.issue("123456")
	flow.issue("654321")
	assert flow.verify("123456") is False
	_query(db, "UPDATE email_verifications SET expires_at = now()")
	with pytest.raises(ValueError, match="OTP has expired"):
		flow.verify("654321")
	assert _query(db, "SELECT count(verified_at) FROM email_verifications") == [(0,)]


def test_concurrent_verification_is_busy(db, flow, monkeypatch):  # noqa: F811
	flow.issue("123456")
	monkeypatch.setattr(email_verification_repository, "OTP_LOCK_TIMEOUT_MS", 100)
	with psycopg.connect(db) as conn:
		conn.execute("SELECT 1 FROM email_verifications FOR UPDATE")
		with pytest.raises(OTPVerificationBusyError):
			flow.verify("123456")
	assert flow.verify("123456") is True


def test_verification_period_differs_by_flow(db):  # noqa: F811
	request_id = create_join_request(MAIL, "見本", "aoyama-student", {})["id"]
	create_otp_code(request_id, "x", 15)
	register_pre_member("1", "P")
	create_otp_record("1", MAIL, "x", 10)
	assert _query(db, """
		SELECT join_request_id IS NOT NULL, round(extract(epoch FROM expires_at - created_at) / 60)::int
		FROM email_verifications ORDER BY 1
	""") == [(False, 10), (True, 15)]


def test_used_code_of_each_flow(db):  # noqa: F811
	"""仮入会では使えず、本入会では認証済みと答える（まとめる前と同じ）"""
	request_id = create_join_request(MAIL, "見本", "aoyama-student", {})["id"]
	create_otp_code(request_id, hash_otp_code("123456"))
	verify_otp(request_id, "123456")
	with pytest.raises(ValueError, match="No active OTP found"):
		verify_otp(request_id, "123456")
	register_pre_member("1", "P")
	create_otp_record("1", MAIL, hash_otp_code("123456"), 10)
	verify_otp_transactional("1", "123456")
	assert verify_otp_transactional("1", "000000") is OTPVerificationResult.ALREADY_VERIFIED


def _save_profile(discord_id="1"):
	return upsert_student_profile_and_promote(
		f"p{discord_id}", discord_id, "15826001", "見本", "みほん", "学科", "", "000", MAIL, [MEMBER],
		audit=AUDIT, pre_member_role_id=PRE, sub_user_role_ids=[SUB],
	)


def test_profile_needs_latest_verified_code_of_same_mail(db):  # noqa: F811
	register_pre_member("1", "P")
	register_paid_invitation("1", None, "999", AUDIT)
	# 仮入会の申請で同じメールを認証していても、本入会の認証にはならない
	request_id = create_join_request(MAIL, "見本", "aoyama-student", {})["id"]
	create_otp_code(request_id, hash_otp_code("123456"))
	verify_otp(request_id, "123456")
	assert get_latest_verified_otp("1") is None
	with pytest.raises(StudentEmailNotVerifiedError, match=OTP_NOT_VERIFIED):
		_save_profile()

	create_otp_record("1", OTHER_MAIL, hash_otp_code("123456"), 10)
	assert get_latest_verified_otp("1") == {"verified": False}
	verify_otp_transactional("1", "123456")
	assert get_latest_verified_otp("1") == {"verified": True}
	with pytest.raises(StudentEmailNotVerifiedError, match=OTP_EMAIL_MISMATCH):
		_save_profile()

	create_otp_record("1", MAIL, hash_otp_code("123456"), 10)
	with pytest.raises(StudentEmailNotVerifiedError, match=OTP_NOT_VERIFIED):
		_save_profile()
	verify_otp_transactional("1", "123456")
	assert _save_profile().promoted is True


def test_code_of_other_person_is_not_used(db):  # noqa: F811
	for discord_id in ("1", "2"):
		register_pre_member(discord_id, "P")
	create_otp_record("1", MAIL, hash_otp_code("123456"), 10)
	with pytest.raises(ValueError, match="No active OTP found"):
		verify_otp_transactional("2", "123456")
	assert get_latest_verified_otp("2") is None
	# 人のいないアカウントには、ほかの行が当たらない
	with pytest.raises(ValueError, match="No active OTP found"):
		verify_otp_transactional("9", "123456")


def test_person_is_created_for_account_without_person(db):  # noqa: F811
	create_otp_record("1", MAIL, hash_otp_code("123456"), 10)
	assert verify_otp_transactional("1", "123456") is OTPVerificationResult.VERIFIED


def test_codes_move_to_owner_of_sub_account(db):  # noqa: F811
	"""サブアカウントに登録すると前の人は消えるため、認証コードは持ち主に移す"""
	register_pre_member("1", "P")
	register_paid_invitation("1", None, "999", AUDIT)
	create_otp_record("1", MAIL, hash_otp_code("123456"), 10)
	verify_otp_transactional("1", "123456")
	_save_profile()
	register_pre_member("2", "P")
	create_otp_record("2", OTHER_MAIL, "x", 10)
	create_invite("1", "hash")
	register_sub_account("hash", "2", AUDIT)
	assert _query(db, """
		SELECT a.discord_id, v.email FROM email_verifications v
		JOIN discord_accounts a ON a.person_id = v.person_id AND a.account_type = 'main' ORDER BY v.created_at
	""") == [("1", MAIL), ("1", OTHER_MAIL)]


@pytest.mark.parametrize("columns, values", [("email", "'x'"), ("email, join_request_id, person_id", "'x', 'j1', md5('1')::uuid")])
def test_target_must_be_request_or_person(db, columns, values):  # noqa: F811
	_query(db, """
		INSERT INTO people (id) VALUES (md5('1')::uuid);
		INSERT INTO join_requests (id, email, name, form_type) VALUES ('j1', 'x@example.com', '見本', 'aoyama-student');
	""")
	with pytest.raises(psycopg.errors.CheckViolation):
		_query(db, f"INSERT INTO email_verifications ({columns}, code_hash, expires_at) VALUES ({values}, 'x', now())")


def test_migration_keeps_old_tables():
	"""発行済みのコードは移さず、古いテーブルの行もそのまま残す"""
	with _temporary_db() as url:
		_alembic(url, "upgrade", "0024_memberships")
		_query(url, f"""
			INSERT INTO join_requests (id, email, name, form_type) VALUES ('j1', '{MAIL}', '見本', 'aoyama-student');
			INSERT INTO otp_codes (id, join_request_id, code_hash, expires_at) VALUES ('c1', 'j1', 'x', now());
			INSERT INTO otp_records (id, discord_id, email_aoyama, code, expires_at) VALUES ('r1', '1', '{MAIL}', 'x', now());
		""")
		for _ in range(2):
			_alembic(url, "upgrade", "0025_email_verifications")
			assert _query(url, """
				SELECT (SELECT count(*) FROM otp_codes), (SELECT count(*) FROM otp_records), (SELECT count(*) FROM email_verifications)
			""") == [(1, 1, 0)]
			_alembic(url, "downgrade", "0024_memberships")
