"""仮入会アンケート（join_requests.metadata.survey）と流入元パラメータ（metadata.src）の検証（#309）"""

import logging

import pytest

from app.api.v1 import join as join_api
from app.services import provisional_survey as survey_module
from app.services.provisional_survey import SURVEY_VERSION, sanitize_join_metadata, validate_survey
from tests.request_factory import make_request

NULL_ANSWERS = {
	"circle_search_channels": None,
	"circle_search_other": None,
	"digitart_first_channel": None,
	"digitart_first_channel_other": None,
	"join_reasons": None,
	"join_reasons_other": None,
	"interested_fields": None,
	"interested_fields_other": None,
}


def answered(**answers):
	return {"version": SURVEY_VERSION, "skipped": False, **NULL_ANSWERS, **answers}


def test_valid_answers_are_kept():
	survey = answered(
		circle_search_channels=["対面の新歓・ビラ・体験会", "その他"],
		circle_search_other="  学内の掲示  ",
		digitart_first_channel="先輩・友人からの紹介",
		join_reasons=["実際に作品を作れそう", "就活・キャリアに活かせそう"],
		interested_fields=["ゲーム開発"],
	)
	result = validate_survey(survey)
	assert result["circle_search_other"] == "学内の掲示"
	assert result["digitart_first_channel"] == "先輩・友人からの紹介"
	assert result["join_reasons"] == ["実際に作品を作れそう", "就活・キャリアに活かせそう"]


def test_other_accepts_emoji_joined_by_zwj():
	# 🙇‍♂️ は ZWJ（U+200D、カテゴリ Cf）でつながった合成絵文字
	emoji = "\U0001f647\u200d\u2642\ufe0f"
	survey = answered(join_reasons=["その他"], join_reasons_other=f"よろしくお願いします{emoji}")
	assert validate_survey(survey)["join_reasons_other"] == f"よろしくお願いします{emoji}"


def test_skipped_survey_is_kept_with_null_answers():
	survey = {"version": SURVEY_VERSION, "skipped": True, **NULL_ANSWERS}
	assert validate_survey(survey) == survey


def test_partially_answered_survey_keeps_nulls():
	survey = answered(interested_fields=["まだ決めていない"])
	assert validate_survey(survey) == survey


@pytest.mark.parametrize(
	"survey",
	[
		pytest.param("not a dict", id="not-dict"),
		pytest.param({**answered(), "extra": 1}, id="extra-key"),
		pytest.param({k: v for k, v in answered().items() if k != "join_reasons"}, id="missing-key"),
		pytest.param({**answered(), "version": "2026-v1"}, id="unknown-version"),
		pytest.param({**answered(), "skipped": "false"}, id="skipped-not-bool"),
		pytest.param({**answered(interested_fields=["ゲーム開発"]), "skipped": True}, id="skipped-with-answers"),
		pytest.param(answered(circle_search_channels=["存在しない選択肢"]), id="unknown-choice"),
		pytest.param(answered(circle_search_channels=["他団体のコラボ・紹介"]), id="q2-only-choice-in-q1"),
		pytest.param(answered(digitart_first_channel="サークルまとめアカウント（Instagram等）"), id="q1-only-choice-in-q2"),
		pytest.param(answered(digitart_first_channel=["先輩・友人からの紹介"]), id="single-as-list"),
		pytest.param(answered(circle_search_channels=[]), id="empty-list"),
		pytest.param(answered(interested_fields=["ゲーム開発", "ゲーム開発"]), id="duplicated"),
		pytest.param(
			answered(join_reasons=["未経験から始められそう", "実際に作品を作れそう", "就活・キャリアに活かせそう"]),
			id="too-many-reasons",
		),
		pytest.param(answered(interested_fields=["まだ決めていない", "ゲーム開発"]), id="undecided-with-others"),
		pytest.param(answered(join_reasons=["実際に作品を作れそう"], join_reasons_other="記入"), id="other-without-choice"),
		pytest.param(answered(join_reasons=["その他"], join_reasons_other="a" * 201), id="other-too-long"),
		pytest.param(answered(join_reasons=["その他"], join_reasons_other="   "), id="other-blank"),
		pytest.param(answered(join_reasons=["その他"], join_reasons_other="改行\nあり"), id="other-control-char"),
		pytest.param(answered(join_reasons=["その他"], join_reasons_other="向き\u202eあり"), id="other-format-char"),
	],
)
def test_invalid_survey_is_dropped_and_other_metadata_is_kept(survey):
	result = sanitize_join_metadata({"student_id": "1A234567", "survey": survey})
	assert result == {"student_id": "1A234567"}


@pytest.mark.parametrize("src", ["aoyama_flyer_bldg17", "a" * 64])
def test_valid_src_is_kept(src):
	assert sanitize_join_metadata({"src": src}) == {"src": src}


@pytest.mark.parametrize("src", ["", "Aoyama", "x-post", "a" * 65, 123, None])
def test_invalid_src_is_dropped(src):
	assert sanitize_join_metadata({"year": 2027, "src": src}) == {"year": 2027}


def test_none_metadata_stays_none():
	assert sanitize_join_metadata(None) is None


def test_dropped_survey_log_does_not_contain_answers(caplog):
	secret = "ログに出してはいけない記入"
	with caplog.at_level(logging.WARNING, logger=survey_module.__name__):
		sanitize_join_metadata({"survey": answered(join_reasons=["実際に作品を作れそう"], join_reasons_other=secret)})
	assert caplog.records, "捨てたことはログに残す"
	assert all(secret not in record.getMessage() for record in caplog.records)


@pytest.mark.asyncio
@pytest.mark.parametrize(
	("metadata", "expected"),
	[
		pytest.param(
			{"student_id": "1A234567", "survey": answered(interested_fields=["ゲーム開発"]), "src": "aoyama_flyer"},
			{"student_id": "1A234567", "survey": answered(interested_fields=["ゲーム開発"]), "src": "aoyama_flyer"},
			id="valid",
		),
		pytest.param(
			{"student_id": "1A234567", "survey": answered(interested_fields=["不正"]), "src": "bad-src"},
			{"student_id": "1A234567"},
			id="invalid-dropped",
		),
	],
)
async def test_join_request_saves_sanitized_metadata(monkeypatch, metadata, expected):
	"""申請は通し、検証済みの metadata を join_requests に保存する"""
	saved = {}

	def fake_create_join_request(**kwargs):
		saved.update(kwargs)
		return {"id": "request-id", "email": kwargs["email"], "name": kwargs["name"], "form_type": kwargs["form_type"], "status": "pending"}

	class FakeBrevoClient:
		async def send_otp_email(self, **kwargs):
			return {"status": "success"}

	monkeypatch.setattr(join_api.repository, "create_join_request", fake_create_join_request)
	monkeypatch.setattr(join_api.repository, "create_otp_code", lambda **kwargs: None)
	monkeypatch.setattr(join_api, "hash_otp_code", lambda code: "hashed")
	monkeypatch.setattr(join_api, "BrevoClient", FakeBrevoClient)

	response = await join_api.request_otp(
		join_api.JoinRequestCreate(
			email="applicant@example.com",
			confirm_email="applicant@example.com",
			name="テスト 太郎",
			form_type="aoyama-student",
			metadata=metadata,
		),
		make_request(),
	)

	assert response.status == "pending"
	assert saved["metadata"] == expected


@pytest.mark.parametrize("value", [123, ["見本学部"], "x" * 101, "見本\x00学部"])
def test_invalid_student_id_and_department_are_dropped(value):
	"""列に保存できない値は、その項目だけを捨てる（#366）"""
	assert sanitize_join_metadata({"student_id": value, "department": value, "year": 2027}) == {"year": 2027}


def test_valid_student_id_and_department_are_kept():
	metadata = {"student_id": "1A234567", "department": "見本学部 見本学科"}
	assert sanitize_join_metadata(metadata) == metadata
