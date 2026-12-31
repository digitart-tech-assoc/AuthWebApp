"""仮入会の認証で join_requests.status を verified にすること、認証済みの申請への再申請の扱い（#306）

実DBには接続せず、カーソルを模したモックで、実行される SQL と渡す値を検証する。
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from app.api.v1 import join as join_api
from app.db import otp_repository
from app.services.join_metadata import PENDING_APPLICATION_KEY, merge_join_metadata, merge_survey
from app.utils.otp import hash_otp_code
from tests.request_factory import make_request

# テストデータは架空の値だけを使う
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


def survey(skipped=False, version="2027-v1", **answers):
	return {"version": version, "skipped": skipped, **NULL_ANSWERS, **answers}


# ============================================================================
# 申請内容を合わせる規則
# ============================================================================


def test_new_values_win_and_empty_new_values_keep_old():
	old = {"student_id": "10000000", "src": "131", "department": "見本学部 見本学科"}
	new = {"student_id": "10000001", "src": None, "department": ""}
	assert merge_join_metadata(old, new) == {"student_id": "10000001", "src": "131", "department": "見本学部 見本学科"}


def test_new_keys_are_added_and_pending_application_is_dropped():
	old = {"year": 2027, PENDING_APPLICATION_KEY: {"name": "x"}}
	assert merge_join_metadata(old, {"src": "51"}) == {"year": 2027, "src": "51"}


def test_skipped_or_missing_new_survey_keeps_old_survey():
	old = survey(join_reasons=["実際に作品を作れそう"])
	assert merge_survey(old, survey(skipped=True, **NULL_ANSWERS)) == old
	assert merge_survey(old, None) == old
	assert merge_join_metadata({"survey": old}, {"student_id": "10000000"})["survey"] == old


def test_skipped_new_survey_is_kept_when_there_is_no_old_survey():
	new = survey(skipped=True)
	assert merge_survey(None, new) == new


def test_answered_questions_win_and_unanswered_questions_keep_old_pair():
	old = survey(
		circle_search_channels=["その他"],
		circle_search_other="学内の掲示",
		join_reasons=["実際に作品を作れそう"],
	)
	new = survey(
		circle_search_channels=None,
		digitart_first_channel="先輩・友人からの紹介",
		join_reasons=["就活・キャリアに活かせそう"],
	)
	merged = merge_survey(old, new)
	# 答えなかった設問は、回答と「その他」の記入の組ごと古い方を残す
	assert merged["circle_search_channels"] == ["その他"]
	assert merged["circle_search_other"] == "学内の掲示"
	assert merged["digitart_first_channel"] == "先輩・友人からの紹介"
	assert merged["join_reasons"] == ["就活・キャリアに活かせそう"]
	assert merged["skipped"] is False


def test_answered_question_replaces_old_pair_including_other_text():
	old = survey(join_reasons=["その他"], join_reasons_other="古い記入")
	new = survey(join_reasons=["実際に作品を作れそう"])
	merged = merge_survey(old, new)
	assert merged["join_reasons"] == ["実際に作品を作れそう"]
	# 「その他」を選んでいないのに記入だけが残ることはない
	assert merged["join_reasons_other"] is None


def test_answered_new_survey_replaces_skipped_or_different_version_old_survey():
	new = survey(join_reasons=["実際に作品を作れそう"])
	assert merge_survey(survey(skipped=True), new) == new
	assert merge_survey(survey(version="2026", circle_search_channels=["x"]), new) == new


# ============================================================================
# DB の処理（モック）
# ============================================================================


class _ScriptedCursor:
	def __init__(self, conn):
		self._conn = conn

	def __enter__(self):
		return self

	def __exit__(self, *args):
		return False

	def execute(self, sql, params=None):
		self._conn.executed.append((" ".join(sql.split()), params))

	def fetchone(self):
		return self._conn.rows.pop(0) if self._conn.rows else None


class _ScriptedConnection:
	"""fetchone が順に返す行を rows に並べておく"""

	def __init__(self, rows):
		self.rows = list(rows)
		self.executed: list[tuple[str, object]] = []
		self.committed = False

	def __enter__(self):
		return self

	def __exit__(self, *args):
		return False

	def cursor(self):
		return _ScriptedCursor(self)

	def commit(self):
		self.committed = True

	def rollback(self):
		pass


def _use(monkeypatch, conn):
	monkeypatch.setattr(otp_repository, "_connect", lambda: conn)
	return conn


NOW = datetime(2027, 4, 1, tzinfo=timezone.utc)


def _returned(name="見本 太郎", form_type="aoyama-student", status="pending", metadata=None):
	return ("req-1", "a0000000@aoyama.ac.jp", name, form_type, status, metadata or {}, NOW, NOW)


def _updates(conn):
	return [(sql, params) for sql, params in conn.executed if sql.startswith("UPDATE join_requests")]


def test_reapplication_to_unverified_request_merges_metadata(monkeypatch):
	conn = _use(monkeypatch, _ScriptedConnection([("req-1", "pending", {"student_id": "10000000", "src": "131"}), _returned()]))
	otp_repository.create_join_request("a0000000@aoyama.ac.jp", "見本 太郎", "aoyama-student", {"student_id": "10000000"})
	(sql, params), = _updates(conn)
	assert "status = 'pending'" in sql
	assert json.loads(params[2]) == {"student_id": "10000000", "src": "131"}


def test_reapplication_to_verified_request_keeps_application_until_verified(monkeypatch):
	old = {"student_id": "10000000", "src": "131"}
	conn = _use(monkeypatch, _ScriptedConnection([("req-1", "verified", old), _returned(status="verified")]))
	result = otp_repository.create_join_request("a0000000@aoyama.ac.jp", "見本 次郎", "aoyama-student", {"student_id": "10000001"})
	(sql, params), = _updates(conn)
	# 氏名・申請区分・状態は変えず、新しい内容は pending_application に置く
	assert "SET metadata = %s, updated_at = now()" in sql
	assert "name" not in sql.split("SET")[1].split("WHERE")[0]
	assert json.loads(params[0]) == {
		**old,
		PENDING_APPLICATION_KEY: {"name": "見本 次郎", "form_type": "aoyama-student", "metadata": {"student_id": "10000001"}},
	}
	assert result["status"] == "verified"


def test_reapplication_to_completed_request_is_rejected(monkeypatch):
	_use(monkeypatch, _ScriptedConnection([("req-1", "completed", {})]))
	with pytest.raises(ValueError):
		otp_repository.create_join_request("a0000000@aoyama.ac.jp", "見本 太郎", "aoyama-student", {})


def test_existing_request_is_locked_while_checking(monkeypatch):
	conn = _use(monkeypatch, _ScriptedConnection([None, _returned()]))
	otp_repository.create_join_request("a0000000@aoyama.ac.jp", "見本 太郎", "aoyama-student", {})
	assert conn.executed[0][0].endswith("FOR UPDATE")


def _otp_row(code="123456"):
	return ("otp-1", hash_otp_code(code), datetime.now(timezone.utc) + timedelta(minutes=10), 0, None)


def test_successful_verification_marks_request_verified_in_same_transaction(monkeypatch):
	conn = _use(monkeypatch, _ScriptedConnection([_otp_row(), ({"student_id": "10000000"},)]))
	assert otp_repository.verify_otp("req-1", "123456") is True
	(sql, params), (link_sql, link_params) = _updates(conn)
	assert "status = CASE WHEN status = 'completed' THEN status ELSE 'verified' END" in sql
	assert params == ("req-1",)
	# 認証済みにしてから、同じ大学メールの人に結び付ける（#366）
	assert "SET person_id" in link_sql and link_params == ("req-1",)
	# OTP の更新と申請の更新を、1 回のコミットでまとめて確定する
	assert conn.committed
	statements = [sql for sql, _ in conn.executed]
	assert statements.index(next(s for s in statements if s.startswith("UPDATE otp_codes"))) < statements.index(sql)


def test_successful_verification_applies_pending_application(monkeypatch):
	old = {"student_id": "10000000", "src": "131", "survey": survey(join_reasons=["実際に作品を作れそう"])}
	pending = {
		"name": "見本 次郎",
		"form_type": "aoyama-student",
		"metadata": {"student_id": "10000001", "survey": survey(skipped=True)},
	}
	conn = _use(
		monkeypatch,
		_ScriptedConnection([_otp_row(), ({**old, PENDING_APPLICATION_KEY: pending},)]),
	)
	otp_repository.verify_otp("req-1", "123456")
	(sql, params), _ = _updates(conn)
	assert params[0] == "見本 次郎"
	assert params[1] == "aoyama-student"
	# 新しい値を優先し、空（スキップしたアンケート）なら古い値を残す。pending_application は消す
	assert json.loads(params[2]) == {"student_id": "10000001", "src": "131", "survey": old["survey"]}
	assert params[3] == "req-1"


def test_failed_verification_does_not_touch_request(monkeypatch):
	conn = _use(monkeypatch, _ScriptedConnection([_otp_row("123456")]))
	with pytest.raises(ValueError):
		otp_repository.verify_otp("req-1", "654321")
	assert _updates(conn) == []


# ============================================================================
# 申請 API の応答
# ============================================================================


@pytest.mark.asyncio
async def test_reapplication_response_does_not_reveal_existing_application(monkeypatch):
	"""認証済みの申請への再申請で、既存の申請の氏名・区分・状態を応答に入れない（#316）

	応答に既存の行の値を入れると、ログイン不要の API からメールアドレスだけで登録者の氏名や登録の有無を調べられる。
	"""
	existing = {
		"id": "req-1",
		"email": "a0000000@aoyama.ac.jp",
		"name": "登録 済子",
		"form_type": "aoyama-student",
		"status": "verified",
	}

	class FakeBrevoClient:
		async def send_otp_email(self, **kwargs):
			return {"status": "success"}

	monkeypatch.setattr(join_api.repository, "create_join_request", lambda **kwargs: existing)
	monkeypatch.setattr(join_api.repository, "create_otp_code", lambda **kwargs: None)
	monkeypatch.setattr(join_api, "hash_otp_code", lambda code: "hashed")
	monkeypatch.setattr(join_api, "BrevoClient", FakeBrevoClient)

	response = await join_api.request_otp(
		join_api.JoinRequestCreate(
			email="a0000000@aoyama.ac.jp",
			confirm_email="a0000000@aoyama.ac.jp",
			name="見本 次郎",
			form_type="contact",
			metadata={},
		),
		make_request(),
	)

	assert response.id == "req-1"
	assert response.name == "見本 次郎"
	assert response.form_type == "contact"
	assert response.status == "pending"
	assert "登録 済子" not in response.model_dump_json()
