"""本入会アンケート（版 2027-v1）の回答の検証と、仮入会の申請との照合（#310）"""

import logging

import pytest
from fastapi import HTTPException

from app.api.v1 import survey as survey_api
from app.services.member_survey import (
	ANSWER_KEYS,
	FEEDBACK_MAX_LENGTH,
	InvalidMemberSurveyError,
	match_provisional_request,
	normalize_name,
	validate_member_answers,
)

# テストデータは架空の値だけを使う
NAME = "見本 太郎"
DEPARTMENT = "見本学部 見本学科"
STUDENT_NUMBER = "10000000"
AOYAMA_EMAIL = "a0000000@aoyama.ac.jp"
ANSWERED_SURVEY = {"survey": {"version": "2027-v1", "skipped": False}}
SKIPPED_SURVEY = {"survey": {"version": "2027-v1", "skipped": True}}


def answers(**values):
	return {**dict.fromkeys(ANSWER_KEYS), **values}


# ============================================================================
# 回答の検証
# ============================================================================


def test_all_null_answers_are_valid():
	assert validate_member_answers(answers()) == answers()


def test_valid_answers_are_normalized():
	result = validate_member_answers(
		answers(
			decision_reasons=["先輩やメンバーの雰囲気が良かった", "その他"],
			decision_reasons_other="  友人に誘われた  ",
			motivations=["スキルアップ・学習", "趣味として楽しみたい"],
			engagement_preference="まだわからない",
			circle_search_channels=["サークルまとめアカウント（Instagram等）"],
			digitart_first_channel="他団体のコラボ・紹介",
			feedback="  案内のメールが\n分かりにくかった  ",
		)
	)
	assert result["decision_reasons_other"] == "友人に誘われた"
	assert result["engagement_preference"] == "まだわからない"
	assert result["feedback"] == "案内のメールが\n分かりにくかった"


@pytest.mark.parametrize(
	"value",
	[
		None,
		[],
		{**answers(), "extra": None},
		{key: None for key in ANSWER_KEYS if key != "feedback"},
	],
)
def test_unexpected_shape_is_rejected(value):
	with pytest.raises(InvalidMemberSurveyError):
		validate_member_answers(value)


@pytest.mark.parametrize(
	"values",
	[
		{"decision_reasons": ["体験会・講座が楽しかった／学べた", "同じ学部・興味の仲間がいた", "その他"]},
		{"decision_reasons": []},
		{"decision_reasons": ["知らない選択肢"]},
		{"motivations": ["スキルアップ・学習", "スキルアップ・学習"]},
		{"engagement_preference": ["まだわからない"]},
		{"engagement_preference": "その他"},
		# 補完の設問は仮入会と同じ選択肢。2026 年度の文言は使えない
		{"circle_search_channels": ["公式ウェブサイト"]},
		{"digitart_first_channel": "サークルまとめアカウント（Instagram等）"},
		{"motivations_other": "記入"},
		{"motivations": ["その他"], "motivations_other": "   "},
		{"feedback": "a" * (FEEDBACK_MAX_LENGTH + 1)},
		{"feedback": "制御\x00文字"},
		{"feedback": "向き\u202e文字"},
		{"feedback": 123},
	],
)
def test_invalid_answers_are_rejected(values):
	with pytest.raises(InvalidMemberSurveyError):
		validate_member_answers(answers(**values))


def test_emoji_joined_by_zwj_is_accepted():
	# 🙇‍♂️ は ZWJ（U+200D、カテゴリ Cf）でつながった合成絵文字。任意の設問で手続きが止まらないようにする
	emoji = "\U0001f647\u200d\u2642\ufe0f"
	result = validate_member_answers(
		answers(feedback=f"ありがとうございます{emoji}", motivations=["その他"], motivations_other=f"作品づくり{emoji}")
	)
	assert result["feedback"] == f"ありがとうございます{emoji}"
	assert result["motivations_other"] == f"作品づくり{emoji}"


def test_blank_feedback_is_stored_as_null():
	assert validate_member_answers(answers(feedback="  \n ")) == answers()


# ============================================================================
# 照合
# ============================================================================


def test_normalize_name_ignores_width_and_spaces():
	assert normalize_name("見本　太郎") == normalize_name(" 見本 太郎 ") == "見本太郎"
	assert normalize_name("ﾐﾎﾝ") == normalize_name("ミホン")


def _match(by_email=None, by_department=()):
	return match_provisional_request(
		aoyama_email=AOYAMA_EMAIL,
		name=NAME,
		department=DEPARTMENT,
		find_by_email=lambda email: by_email if email == AOYAMA_EMAIL else None,
		find_prospective_by_department=lambda department: list(by_department) if department == DEPARTMENT else [],
	)


def test_email_match_is_preferred():
	result = _match(
		by_email={"id": "req-email", "metadata": ANSWERED_SURVEY},
		by_department=[{"id": "req-name", "name": NAME, "metadata": ANSWERED_SURVEY}],
	)
	assert (result.join_request_id, result.method, result.needs_channel_questions) == ("req-email", "email", False)


@pytest.mark.parametrize("metadata", [None, {}, {"student_id": STUDENT_NUMBER}, SKIPPED_SURVEY, {"survey": "broken"}])
def test_channel_questions_are_needed_when_provisional_survey_is_missing_or_skipped(metadata):
	result = _match(by_email={"id": "req-email", "metadata": metadata})
	assert result.method == "email"
	assert result.needs_channel_questions is True


def test_name_and_department_match_ignores_spacing():
	result = _match(by_department=[{"id": "req-name", "name": "見本　太郎", "metadata": ANSWERED_SURVEY}])
	assert (result.join_request_id, result.method, result.needs_channel_questions) == ("req-name", "name_department", False)


def test_ambiguous_name_and_department_match_is_not_linked():
	result = _match(
		by_department=[
			{"id": "req-1", "name": NAME, "metadata": ANSWERED_SURVEY},
			{"id": "req-2", "name": NAME, "metadata": ANSWERED_SURVEY},
		]
	)
	assert (result.join_request_id, result.method, result.needs_channel_questions) == (None, "none", True)


def test_different_name_is_not_linked():
	result = _match(by_department=[{"id": "req-1", "name": "見本 花子", "metadata": ANSWERED_SURVEY}])
	assert result.method == "none"


# ============================================================================
# API
# ============================================================================


@pytest.fixture(autouse=True)
def reset_limiter():
	survey_api._match_limiter.reset()
	yield
	survey_api._match_limiter.reset()


@pytest.fixture
def eligible(monkeypatch):
	async def ok(discord_id):
		return None

	monkeypatch.setattr(survey_api, "_ensure_registration_eligible", ok)


@pytest.fixture
def lookups(monkeypatch):
	state = {"by_email": None, "by_department": []}
	monkeypatch.setattr(survey_api.repository, "find_join_request_by_email", lambda email: state["by_email"])
	monkeypatch.setattr(
		survey_api.repository, "find_prospective_join_requests_by_department", lambda department: state["by_department"]
	)
	return state


def applicant():
	return survey_api.SurveyApplicant(student_number=STUDENT_NUMBER, name=NAME, department=DEPARTMENT)


@pytest.mark.asyncio
async def test_match_returns_only_the_result(eligible, lookups):
	lookups["by_department"] = [{"id": "req-name", "name": NAME, "metadata": ANSWERED_SURVEY}]
	result = await survey_api.match_survey(applicant(), principal={"discord_id": "discord-1"})
	assert result.model_dump() == {"matched": True, "method": "name_department", "needs_channel_questions": False}


@pytest.mark.asyncio
async def test_match_requires_discord_account(lookups):
	with pytest.raises(HTTPException) as exc:
		await survey_api.match_survey(applicant(), principal={"auth_type": "internal"})
	assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_match_requires_registration_eligibility(monkeypatch, lookups):
	async def not_eligible(discord_id):
		raise HTTPException(status_code=403, detail="not eligible")

	monkeypatch.setattr(survey_api, "_ensure_registration_eligible", not_eligible)
	with pytest.raises(HTTPException) as exc:
		await survey_api.match_survey(applicant(), principal={"discord_id": "discord-1"})
	assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_match_is_rate_limited_per_discord_account(eligible, lookups):
	for _ in range(survey_api.SURVEY_MATCH_RATE_LIMIT):
		await survey_api.match_survey(applicant(), principal={"discord_id": "discord-1"})
	with pytest.raises(HTTPException) as exc:
		await survey_api.match_survey(applicant(), principal={"discord_id": "discord-1"})
	assert exc.value.status_code == 429
	# 別の人は制限を受けない
	await survey_api.match_survey(applicant(), principal={"discord_id": "discord-2"})


@pytest.fixture
def saved(monkeypatch):
	calls = []
	monkeypatch.setattr(survey_api.repository, "get_student_profile", lambda discord_id: None)

	def save(profile_id, student_number, join_request_id, **kwargs):
		calls.append({"join_request_id": join_request_id, **kwargs})
		return {"id": 1, "created_at": None}

	monkeypatch.setattr(survey_api.repository, "save_member_survey_response", save)
	return calls


def survey_request(**values):
	return survey_api.SurveyRequest(
		version="2027-v1", student_number=STUDENT_NUMBER, name=NAME, department=DEPARTMENT, answers=answers(**values)
	)


@pytest.mark.asyncio
async def test_submit_saves_answers_with_server_side_match(lookups, saved):
	lookups["by_email"] = {"id": "req-email", "metadata": ANSWERED_SURVEY}
	await survey_api.submit_survey(survey_request(motivations=["スキルアップ・学習"]), principal={"discord_id": "discord-1"})
	assert saved == [
		{
			"join_request_id": "req-email",
			"survey_version": "2027-v1",
			"match_method": "email",
			"answers": answers(motivations=["スキルアップ・学習"]),
			"discord_id": "discord-1",
		}
	]
	# 氏名・学部学科は回答と一緒に保存しない
	assert NAME not in str(saved) and DEPARTMENT not in str(saved)


@pytest.mark.asyncio
async def test_submit_rejects_invalid_answers_without_logging_them(lookups, saved, caplog):
	caplog.set_level(logging.WARNING)
	with pytest.raises(HTTPException) as exc:
		await survey_api.submit_survey(
			survey_request(feedback="x" * (FEEDBACK_MAX_LENGTH + 1)), principal={"discord_id": "discord-1"}
		)
	assert exc.value.status_code == 422
	assert saved == []
	assert "xxxx" not in caplog.text


@pytest.mark.asyncio
async def test_submit_saves_as_unmatched_when_lookup_fails(monkeypatch, saved, caplog):
	def broken(email):
		raise RuntimeError(f"lookup failed for {email}")

	monkeypatch.setattr(survey_api.repository, "find_join_request_by_email", broken)
	await survey_api.submit_survey(survey_request(), principal={"discord_id": "discord-1"})
	assert saved[0]["match_method"] == "none"
	assert saved[0]["join_request_id"] is None
	assert AOYAMA_EMAIL not in caplog.text


def test_unknown_version_is_rejected():
	with pytest.raises(ValueError):
		survey_api.SurveyRequest(
			version="2026", student_number=STUDENT_NUMBER, name=NAME, department=DEPARTMENT, answers=answers()
		)
