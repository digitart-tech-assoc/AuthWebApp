"""学生入会フローの入会資格（pre_member かつ支払済み）サーバーサイド検証のテスト"""

import pytest
from fastapi import HTTPException

from app.api.v1 import student as student_api
from app.core.exceptions import RegistrationNotEligibleError, StudentEmailNotVerifiedError
from app.db.student_repository import PromotionResult
from app.services import profile_role_sync
from tests.request_factory import TEST_AUDIT

INELIGIBLE_CASES = [
	pytest.param(False, True, id="not-pre-member"),
	pytest.param(True, False, id="not-paid"),
	pytest.param(False, False, id="neither"),
]

PRINCIPAL = {"discord_id": "test-discord-id"}


def _set_eligibility(monkeypatch, is_pre_member: bool, is_paid: bool) -> None:
	monkeypatch.setattr(student_api, "_is_pre_member", lambda discord_id: is_pre_member)
	monkeypatch.setattr(student_api, "_is_paid_invitation", lambda discord_id: is_paid)


def _forbid(name: str):
	def _fail(*args, **kwargs):
		pytest.fail(f"{name} must not be called for ineligible users")
	return _fail


def _profile_request() -> student_api.StudentProfileRequest:
	return student_api.StudentProfileRequest(
		student_number="1A234567",
		name="テスト 太郎",
		furigana="テスト タロウ",
		department="テスト学部",
		gender=None,
		phone="09000000000",
	)


@pytest.mark.asyncio
@pytest.mark.parametrize(("is_pre_member", "is_paid"), INELIGIBLE_CASES)
async def test_send_otp_rejects_ineligible_user(monkeypatch, is_pre_member, is_paid):
	_set_eligibility(monkeypatch, is_pre_member, is_paid)
	monkeypatch.setattr(student_api.student_repository, "create_otp_record", _forbid("create_otp_record"))
	monkeypatch.setattr(student_api, "BrevoClient", _forbid("BrevoClient"))

	with pytest.raises(HTTPException) as error:
		await student_api.send_otp(
			student_api.SendOTPRequest(student_number="1A234567", name="テスト 太郎"),
			principal=PRINCIPAL,
		)

	assert error.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize(("is_pre_member", "is_paid"), INELIGIBLE_CASES)
async def test_verify_otp_rejects_ineligible_user(monkeypatch, is_pre_member, is_paid):
	_set_eligibility(monkeypatch, is_pre_member, is_paid)
	monkeypatch.setattr(
		student_api.student_repository,
		"verify_otp_transactional",
		_forbid("verify_otp_transactional"),
	)

	with pytest.raises(HTTPException) as error:
		await student_api.verify_otp(
			student_api.VerifyOTPRequest(code="000000"),
			principal=PRINCIPAL,
		)

	assert error.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize(("is_pre_member", "is_paid"), INELIGIBLE_CASES)
async def test_create_profile_rejects_ineligible_user(monkeypatch, is_pre_member, is_paid):
	_set_eligibility(monkeypatch, is_pre_member, is_paid)
	# OTP 検証済みでも入会資格がなければ本会員化させない
	monkeypatch.setattr(
		student_api.student_repository,
		"get_latest_verified_otp",
		lambda discord_id: {"verified": True},
	)
	monkeypatch.setattr(
		student_api.student_repository,
		"upsert_student_profile_and_promote",
		_forbid("upsert_student_profile_and_promote"),
	)

	with pytest.raises(HTTPException) as error:
		await student_api.create_student_profile(
			_profile_request(),
			principal={**PRINCIPAL, "app_role": "none"},
			audit=TEST_AUDIT,
		)

	assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_create_profile_requires_verified_otp_for_eligible_user(monkeypatch):
	_set_eligibility(monkeypatch, True, True)
	monkeypatch.setattr(student_api.student_repository, "get_latest_verified_otp", lambda discord_id: None)
	monkeypatch.setattr(
		student_api.student_repository,
		"upsert_student_profile_and_promote",
		_forbid("upsert_student_profile_and_promote"),
	)

	with pytest.raises(HTTPException) as error:
		await student_api.create_student_profile(
			_profile_request(),
			principal={**PRINCIPAL, "app_role": "pre_member"},
			audit=TEST_AUDIT,
		)

	assert error.value.status_code == 400


@pytest.mark.asyncio
async def test_create_profile_promotes_eligible_verified_user(monkeypatch):
	_set_eligibility(monkeypatch, True, True)
	monkeypatch.setenv("MEMBER_ROLE_IDS", "member-role")
	monkeypatch.setenv("PRE_MEMBER_ROLE_ID", "pre-member-role")
	monkeypatch.setenv("SUB_USER_ROLE_IDS", "sub-role")
	monkeypatch.delenv("DISCORD_TOKEN", raising=False)
	monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)
	monkeypatch.setattr(
		student_api.student_repository,
		"get_latest_verified_otp",
		lambda discord_id: {"verified": True},
	)
	promote_calls = []
	monkeypatch.setattr(
		student_api.student_repository,
		"upsert_student_profile_and_promote",
		lambda **kwargs: promote_calls.append(kwargs) or PromotionResult("prof_test", True),
	)

	response = await student_api.create_student_profile(
		_profile_request(),
		principal={**PRINCIPAL, "app_role": "pre_member"},
		audit=TEST_AUDIT,
	)

	assert response.profile_id == "prof_test"
	# 本会員化と同一トランザクションで資格を再検証させる
	assert promote_calls[0]["require_eligibility"] is True
	# 割当の更新も本会員化と同じトランザクションで行わせる（#251）
	assert promote_calls[0]["member_role_ids"] == ["member-role"]
	assert promote_calls[0]["pre_member_role_id"] == "pre-member-role"
	# sub垢 の割当がある人を本会員化しないよう、同じトランザクションで確認させる（#264）
	assert promote_calls[0]["sub_user_role_ids"] == ["sub-role"]


@pytest.mark.asyncio
@pytest.mark.parametrize("app_role", ["member", "obog", "admin"])
async def test_create_profile_allows_registered_user_update(monkeypatch, app_role):
	# 既存会員のプロフィール更新は入会資格・OTP 検証の対象外
	monkeypatch.setattr(student_api, "_is_pre_member", _forbid("_is_pre_member"))
	monkeypatch.setattr(student_api, "_is_paid_invitation", _forbid("_is_paid_invitation"))
	monkeypatch.setattr(
		student_api.student_repository,
		"get_latest_verified_otp",
		_forbid("get_latest_verified_otp"),
	)
	monkeypatch.setenv("DISCORD_TOKEN", "dummy-token")
	monkeypatch.setenv("DISCORD_GUILD_ID", "dummy-guild")
	monkeypatch.setenv("MEMBER_ROLE_IDS", "member-role")
	promote_calls = []
	monkeypatch.setattr(
		student_api.student_repository,
		"upsert_student_profile_and_promote",
		lambda **kwargs: promote_calls.append(kwargs) or PromotionResult("prof_test", False),
	)
	# 本会員化しないプロフィール更新では、Discord の member ロールも付けない（obog に付けない, #251）
	monkeypatch.setattr(profile_role_sync, "add_role_to_member", _forbid("add_role_to_member"))

	response = await student_api.create_student_profile(
		_profile_request(),
		principal={**PRINCIPAL, "app_role": app_role},
		audit=TEST_AUDIT,
	)

	assert response.profile_id == "prof_test"
	assert promote_calls[0]["require_eligibility"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("app_role", ["sub_user", "member", "admin"])
async def test_create_profile_returns_403_for_sub_user(monkeypatch, app_role):
	# app_role が member / admin でも、sub_user の行があれば保存時に拒否される（#341）
	monkeypatch.setenv("DISCORD_TOKEN", "dummy-token")
	monkeypatch.setenv("DISCORD_GUILD_ID", "dummy-guild")
	monkeypatch.setenv("MEMBER_ROLE_IDS", "member-role")

	def reject_sub_user(**kwargs):
		raise RegistrationNotEligibleError(student_api.student_repository.NOT_ELIGIBLE_SUB_USER)

	monkeypatch.setattr(student_api.student_repository, "upsert_student_profile_and_promote", reject_sub_user)
	monkeypatch.setattr(profile_role_sync, "add_role_to_member", _forbid("add_role_to_member"))

	with pytest.raises(HTTPException) as error:
		await student_api.create_student_profile(
			_profile_request(),
			principal={**PRINCIPAL, "app_role": app_role},
			audit=TEST_AUDIT,
		)

	assert error.value.status_code == 403
	assert error.value.detail == "サブアカウントは学生プロフィールを登録できません"


@pytest.mark.asyncio
async def test_create_profile_returns_403_when_eligibility_lost_before_promotion(monkeypatch):
	# API 側の資格確認後、本会員化までの間に資格が失効・削除されたケース
	_set_eligibility(monkeypatch, True, True)
	monkeypatch.setenv("DISCORD_TOKEN", "dummy-token")
	monkeypatch.setenv("DISCORD_GUILD_ID", "dummy-guild")
	monkeypatch.setenv("MEMBER_ROLE_IDS", "member-role")
	monkeypatch.setattr(
		student_api.student_repository,
		"get_latest_verified_otp",
		lambda discord_id: {"verified": True},
	)

	def lose_eligibility(**kwargs):
		raise RegistrationNotEligibleError("入会費の支払いが確認できません")

	monkeypatch.setattr(
		student_api.student_repository,
		"upsert_student_profile_and_promote",
		lose_eligibility,
	)
	monkeypatch.setattr(profile_role_sync, "add_role_to_member", _forbid("add_role_to_member"))

	with pytest.raises(HTTPException) as error:
		await student_api.create_student_profile(
			_profile_request(),
			principal={**PRINCIPAL, "app_role": "pre_member"},
			audit=TEST_AUDIT,
		)

	assert error.value.status_code == 403
	assert error.value.detail == "入会費の支払いが確認できません"


@pytest.mark.asyncio
async def test_create_profile_returns_400_when_otp_address_does_not_match(monkeypatch):
	# 別の学生番号の大学メールで認証していた場合は、保存も Discord のロール付与もしない（#360）
	_set_eligibility(monkeypatch, True, True)
	monkeypatch.setenv("DISCORD_TOKEN", "dummy-token")
	monkeypatch.setenv("DISCORD_GUILD_ID", "dummy-guild")
	monkeypatch.setenv("MEMBER_ROLE_IDS", "member-role")
	monkeypatch.setattr(
		student_api.student_repository, "get_latest_verified_otp", lambda discord_id: {"verified": True},
	)

	def reject_mismatch(**kwargs):
		raise StudentEmailNotVerifiedError(student_api.student_repository.OTP_EMAIL_MISMATCH)

	monkeypatch.setattr(student_api.student_repository, "upsert_student_profile_and_promote", reject_mismatch)
	monkeypatch.setattr(profile_role_sync, "add_role_to_member", _forbid("add_role_to_member"))

	with pytest.raises(HTTPException) as error:
		await student_api.create_student_profile(
			_profile_request(),
			principal={**PRINCIPAL, "app_role": "pre_member"},
			audit=TEST_AUDIT,
		)

	assert error.value.status_code == 400
	assert error.value.detail == "認証したメールアドレスと学生番号が一致しません"
	assert "aoyama.ac.jp" not in error.value.detail
	assert "1A234567" not in error.value.detail


# --- 会員が学生番号を変えるときのメール認証（#359） ---

@pytest.mark.asyncio
@pytest.mark.parametrize("app_role", ["member", "admin", "obog"])
async def test_registered_user_can_use_otp(monkeypatch, app_role):
	_set_eligibility(monkeypatch, False, False)
	await student_api._ensure_can_verify_email({**PRINCIPAL, "app_role": app_role}, "test-discord-id")


@pytest.mark.asyncio
async def test_sub_user_cannot_use_otp(monkeypatch):
	_set_eligibility(monkeypatch, True, True)
	with pytest.raises(HTTPException) as error:
		await student_api._ensure_can_verify_email({**PRINCIPAL, "app_role": "sub_user"}, "test-discord-id")
	assert error.value.status_code == 403
