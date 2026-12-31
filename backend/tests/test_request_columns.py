"""申請の項目を列に移す処理と、申請・学生番号・アンケートの制約（#366）を、実際の PostgreSQL で確かめるテスト

MIGRATION_TEST_DATABASE_URL があるときだけ実行する（test_schema_from_alembic.py と同じ）。
どのテストも、終わったときに sync_people との食い違いが残っていないことを db フィクスチャで確認する。
"""

import json
import os
import re
from pathlib import Path

import psycopg
import pytest

from app.core.exceptions import StudentNumberTakenError
from app.db.otp_repository import (
	create_join_request,
	create_otp_code,
	find_prospective_join_requests_by_department,
	verify_otp,
)
from app.db.student_repository import upsert_student_profile_and_promote
from app.scripts import sync_people as script
from app.utils.otp import hash_otp_code
from tests.test_people import db, head_url  # noqa: F401  （フィクスチャ）
from tests.test_schema_from_alembic import _alembic, _query, _temporary_db

pytestmark = pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="MIGRATION_TEST_DATABASE_URL が未設定")

WEEKLY_QUERIES = Path(__file__).resolve().parents[2] / "docs" / "analytics" / "weekly-queries.md"
# 移行の前の集計 SQL。今の SQL のうち、列に移した項目だけが違う
OLD_COLUMNS = {f"jr.{key}": f"(jr.metadata::jsonb ->> '{key}')" for key in ("student_id", "department", "src")}

SURVEY = {
	"version": "2027-v1", "skipped": False, "digitart_first_channel": "その他", "join_reasons": None,
	"circle_search_channels": ["その他"], "interested_fields": None,
}
PENDING = {"name": "見本 次郎", "form_type": "aoyama-student", "metadata": {"student_id": "1A126009"}}
# ID, 区分, 状態, metadata
OLD_REQUESTS = [
	("j1", "aoyama-student", "verified", {"student_id": "15A26001", "src": "131", "survey": SURVEY}),
	("j2", "aoyama-student", "pending", {"student_id": "A1526002", "src": "51"}),
	("j3", "prospective-student", "verified", {"year": 2027, "department": "文学部 見本学科", "src": "zzz"}),
	("j4", "prospective-student", "pending", {"year": 2027, "department": "理工学部 見本学科", "survey": SURVEY}),
	("j5", "aoyama-student", "verified", {"student_id": "1A126005", "pending_application": PENDING}),
	("j6", "aoyama-student", "verified", {"student_id": "", "src": None, "department": 5}),
	("j7", "aoyama-student", "pending", None),
]
COLUMNS = "SELECT id, student_id, department, src, pending_application FROM join_requests ORDER BY id"
MOVED = [
	("j1", "15A26001", None, "131", None),
	("j2", "A1526002", None, "51", None),
	("j3", None, "文学部 見本学科", "zzz", None),
	("j4", None, "理工学部 見本学科", None, None),
	("j5", "1A126005", None, None, PENDING),
	("j6", None, None, None, None),
	("j7", None, None, None, None),
]


def _insert_old_requests(url):
	for request_id, form_type, status, metadata in OLD_REQUESTS:
		value = "NULL" if metadata is None else f"'{json.dumps(metadata, ensure_ascii=False)}'"
		_query(url, f"""
			INSERT INTO join_requests (id, email, name, form_type, status, metadata, created_at)
			VALUES ('{request_id}', '{request_id}@example.com', '見本', '{form_type}', '{status}', {value}, '2027-04-05')
		""")


def _weekly_results(url, replacements=None):
	"""docs の週次集計の SQL（共通部分と 1.〜5.）を実行した結果"""
	common, *queries = re.findall(r"```sql\n(.*?)```", WEEKLY_QUERIES.read_text(encoding="utf-8"), re.S)[:6]
	for new, old in (replacements or {}).items():
		assert new in common
		common = common.replace(f"    {new},\n", f"    {old} AS {new.removeprefix('jr.')},\n").replace(new, old)
	return [_query(url, common + query) for query in queries]


def _application(url):
	return _query(url, "SELECT email, name, status, metadata, student_id, department, src, pending_application FROM join_requests")


def _verify(request_id):
	create_otp_code(request_id, hash_otp_code("123456"))
	verify_otp(request_id, "123456")


@pytest.mark.parametrize("metadata_type", ["json", "jsonb"])
def test_migration_moves_metadata_and_keeps_weekly_results(metadata_type):
	"""metadata は、本番では json 型、開発環境では jsonb 型"""
	with _temporary_db() as url:
		_alembic(url, "upgrade", "0022_person_links")
		_query(url, f"ALTER TABLE join_requests ALTER metadata TYPE {metadata_type} USING metadata::{metadata_type}")
		_insert_old_requests(url)
		before = _weekly_results(url, OLD_COLUMNS)
		assert sum(row[2] for row in before[0]) == len(OLD_REQUESTS) and all(before)

		_alembic(url, "upgrade", "head")
		assert _query(url, COLUMNS) == MOVED
		assert _weekly_results(url) == before

		# 新しいコードは metadata に書かないため、取り消すと列の値を metadata に戻す
		_query(url, "UPDATE join_requests SET metadata = '{}', student_id = '15A26999' WHERE id = 'j1'")
		_alembic(url, "downgrade", "0022_person_links")
		assert _query(url, "SELECT metadata FROM join_requests WHERE id IN ('j1', 'j5') ORDER BY id") == [
			({"student_id": "15A26999", "src": "131"},), ({"student_id": "1A126005", "pending_application": PENDING},),
		]


def test_migration_moves_2026_answers():
	with _temporary_db() as url:
		_alembic(url, "upgrade", "0022_person_links")
		_query(url, """
			INSERT INTO member_survey_responses
				(id, student_number, digitart_channels, digitart_channels_other, motivations, motivations_other, discord_invite_source)
				VALUES (1, '', '["その他"]', '見本の記入', '["趣味として楽しみたい"]', '', '');
			INSERT INTO member_survey_responses (id, student_number, survey_version, answers) VALUES (2, '', '2027-v1', '{"feedback": "x"}');
		""")
		_alembic(url, "upgrade", "head")
		moved = {
			"digitart_channels": ["その他"], "digitart_channels_other": "見本の記入",
			"circle_search_channels": None, "circle_search_other": None,
			"discord_invite_source": None, "discord_invite_other": None,
			"interested_fields": None, "interested_fields_other": None,
			"motivations": ["趣味として楽しみたい"], "motivations_other": None,
		}
		rows = "SELECT survey_version, answers FROM member_survey_responses ORDER BY id"
		assert _query(url, rows) == [("2026-v1", moved), ("2027-v1", {"feedback": "x"})]
		_alembic(url, "downgrade", "0022_person_links")
		assert _query(url, rows) == [(None, None), ("2027-v1", {"feedback": "x"})]


def test_script_fills_columns_written_by_old_code(db):  # noqa: F811
	"""マイグレーションからデプロイまでの間に、古いコードが書いた申請"""
	_insert_old_requests(db)
	assert script.run(apply=True)["requests_filled"] == 5
	assert _query(db, COLUMNS) == MOVED

	# 今のコードで反映した後に、metadata に残っていた古い値で上書きしない
	_verify("j5")
	assert script.run(apply=False)["requests_filled"] == 0
	assert _query(db, "SELECT name, student_id, pending_application FROM join_requests WHERE id = 'j5'") == [
		("見本 次郎", "1A126009", None),
	]


def test_script_keeps_newer_values_in_columns(db):  # noqa: F811
	"""列を埋める前に今のコードで再申請があっても、metadata に残る古い再申請の内容で上書きしない"""
	_insert_old_requests(db)
	create_join_request("j5@example.com", "見本 三郎", "aoyama-student", {"student_id": "1A126008"})
	script.run(apply=True)
	assert _query(db, "SELECT student_id, pending_application->>'name' FROM join_requests WHERE id = 'j5'") == [
		("1A126005", "見本 三郎"),
	]


def test_request_is_saved_and_merged_in_columns(db):  # noqa: F811
	first = create_join_request("Sample@example.com", "見本", "prospective-student", {
		"year": 2027, "department": "見本学部", "src": "131", "pending_application": {"name": "偽"},
	})
	assert _application(db) == [("sample@example.com", "見本", "pending", {"year": 2027}, None, "見本学部", "131", None)]
	assert [row["id"] for row in find_prospective_join_requests_by_department("見本学部")] == [first["id"]]

	# 認証していない申請は、大文字・小文字だけが違うメールでも同じ申請として、空でない値で上書きする
	again = create_join_request("SAMPLE@example.com", "見本", "aoyama-student", {"student_id": "1A126001", "department": ""})
	assert again["id"] == first["id"]
	merged = ("sample@example.com", "見本", "pending", {"year": 2027}, "1A126001", "見本学部", "131", None)
	assert _application(db) == [merged]

	# 認証済みの申請は、もう一度認証するまで変えない
	_verify(first["id"])
	create_join_request("sample@example.com", "見本 次郎", "aoyama-student", {"student_id": "1A126009"})
	assert _application(db) == [(*merged[:2], "verified", *merged[3:7], PENDING)]
	_verify(first["id"])
	assert _application(db) == [
		("sample@example.com", "見本 次郎", "verified", {"year": 2027}, "1A126009", "見本学部", "131", None),
	]


def _save_profile(discord_id, student_number):
	upsert_student_profile_and_promote(
		f"p{discord_id}", discord_id, student_number, "見本", "みほん", "見本学部", "", "000",
		f"{discord_id}@example.com", [], False, sub_user_role_ids=[],
	)


def test_student_number_of_others_is_rejected(db):  # noqa: F811
	_save_profile("1", "1A124001")
	_save_profile("2", "1A124002")
	for discord_id in ("2", "3"):
		with pytest.raises(StudentNumberTakenError) as error:
			_save_profile(discord_id, "1a124001")
		# 学生番号を含む DB の例外を、ログに出るつながりに残さない
		assert error.value.__cause__ is None and error.value.__suppress_context__
	assert _query(db, "SELECT discord_id, student_number FROM student_profiles ORDER BY 1") == [("1", "1A124001"), ("2", "1A124002")]
	# 自分の番号のままの保存はできる
	_save_profile("1", "1a124001")


@pytest.mark.parametrize("sql", [
	"INSERT INTO join_requests (id, email, name, form_type, status) VALUES ('x', 'x@example.com', '', '', 'completed')",
	"INSERT INTO join_requests (id, email, name, form_type) VALUES ('x', 'x@example.com', '', ''), ('y', 'X@example.com', '', '')",
	"INSERT INTO student_profiles (id, discord_id, student_number, name, furigana, department, phone) VALUES ('p', '1', '', '', '', '', '')",
	"INSERT INTO member_survey_responses (student_number, answers) VALUES ('', '{}')",
])
def test_invalid_rows_are_rejected(db, sql):  # noqa: F811
	with pytest.raises(psycopg.IntegrityError):
		_query(db, sql)
