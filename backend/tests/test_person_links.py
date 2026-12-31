"""プロフィール・申請・アンケートと人の結び付け（#366）を、実際の PostgreSQL で確かめるテスト

MIGRATION_TEST_DATABASE_URL があるときだけ実行する（test_schema_from_alembic.py と同じ）。
どのテストも、終わったときに sync_people との食い違いが残っていないことを db フィクスチャで確認する。
"""

import os

import pytest

from app.db.membership_repository import get_pre_member_list_with_users, register_pre_member
from app.db.otp_repository import (
	create_join_request,
	create_otp_code,
	link_discord_account,
	save_member_survey_response,
	verify_otp,
)
from app.db.payment_repository import register_paid_invitation
from app.db.student_repository import upsert_student_profile_and_promote
from app.db.sub_account_repository import create_invite, register_sub_account
from app.scripts import sync_people as script
from app.utils.otp import hash_otp_code
from tests.test_people import AUDIT, MEMBER, PRE, SUB, _add, _save, db, head_url  # noqa: F401  （フィクスチャを含む）
from tests.test_schema_from_alembic import _alembic, _query, _temporary_db

pytestmark = pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="MIGRATION_TEST_DATABASE_URL が未設定")

MAIL = "a5826001@aoyama.ac.jp"

# 1: Discord ID で結び付く申請 / 2: メールで結び付く申請（大文字・小文字の違いは区別しない）とアンケート
# 3: 認証していない申請 / 4: メールを確認していないプロフィール / 5: 同じメールの人が 2 人 / ほかに、誰のものか分からない申請と回答
OLD_ROWS = """
INSERT INTO user_memberships (discord_id, membership_type) SELECT i, 'member' FROM unnest(ARRAY['1','2','3','4','5','6']) AS i;
INSERT INTO student_profiles (id, discord_id, student_number, name, furigana, department, phone, email_aoyama, email_verified)
	SELECT 'p' || i, i, '1A12600' || i, '見本', 'みほん', '学科', '000', CASE i WHEN '6' THEN 'm5' ELSE 'm' || i END || '@example.com', i <> '4'
	FROM unnest(ARRAY['2','3','4','5','6']) AS i;
INSERT INTO join_requests (id, email, name, form_type, status, discord_id) VALUES
	('j1', 'other@example.com', '見本', 'aoyama-student', 'verified', '1'),
	('j2', 'M2@example.com', '見本', 'aoyama-student', 'verified', NULL),
	('j3', 'm3@example.com', '見本', 'aoyama-student', 'pending', NULL),
	('j4', 'm4@example.com', '見本', 'aoyama-student', 'verified', NULL),
	('j5', 'm5@example.com', '見本', 'aoyama-student', 'verified', NULL),
	('j9', 'm9@example.com', '見本', 'aoyama-student', 'verified', NULL);
INSERT INTO member_survey_responses (id, profile_id, student_number, survey_version, answers) VALUES
	(1, 'p2', '1A126002', '2027-v1', '{}'), (2, 'p2', '1A126002', '2027-v1', '{}'), (3, NULL, '', '2026-v1', '{}'), (4, NULL, '', '2026-v1', '{}');
"""
LINKED = {
	"student_profiles": [("p2", "2"), ("p3", "3"), ("p4", "4"), ("p5", "5"), ("p6", "6")],
	"join_requests": [("j1", "1"), ("j2", "2"), ("j3", None), ("j4", None), ("j5", None), ("j9", None)],
	"member_survey_responses": [("1", None), ("2", "2"), ("3", None), ("4", None)],
}


def _links(url, table):
	"""行の ID と、結び付いた人の本アカウント"""
	return _query(url, f"""
		SELECT r.id::text, a.discord_id FROM {table} r
		LEFT JOIN discord_accounts a ON a.person_id = r.person_id AND a.account_type = 'main' ORDER BY r.id::text
	""")


def _all_links(url):
	return {table: _links(url, table) for table in LINKED}


def _answer(discord_id, text, version="2027-v1"):
	return save_member_survey_response(
		None, "", None, survey_version=version, match_method="none", answers={"feedback": text}, discord_id=discord_id,
	)


def _answers(url):
	return _query(url, """
		SELECT a.discord_id, s.survey_version, s.answers->>'feedback' FROM member_survey_responses s
		LEFT JOIN discord_accounts a ON a.person_id = s.person_id AND a.account_type = 'main' ORDER BY s.id
	""")


def _apply_and_verify(email=MAIL, link_hash=None):
	request = create_join_request(email, "見本", "aoyama-student", {})
	create_otp_code(request["id"], hash_otp_code("123456"))
	verify_otp(request["id"], "123456", link_hash)
	return request["id"]


def _join(url, discord_id):
	"""本入会の手続き（支払い → 大学メールの確認 → プロフィールの登録）"""
	register_paid_invitation(discord_id, None, "999", AUDIT)
	_query(url, f"""
		INSERT INTO otp_records (id, discord_id, email_aoyama, code, verified, verified_at, expires_at)
		VALUES ('o{discord_id}', '{discord_id}', '{MAIL}', 'x', TRUE, now(), now())
	""")
	upsert_student_profile_and_promote(
		f"p{discord_id}", discord_id, "15826001", "見本", "みほん", "学科", "", "000", MAIL, [MEMBER],
		audit=AUDIT, pre_member_role_id=PRE, sub_user_role_ids=[SUB],
	)


def test_migration_links_existing_rows():
	with _temporary_db() as url:
		_alembic(url, "upgrade", "0021_payments")
		_query(url, OLD_ROWS)
		_query(url, """
			INSERT INTO people (id) SELECT md5(i::text)::uuid FROM generate_series(1, 6) AS i;
			INSERT INTO discord_accounts (discord_id, person_id) SELECT i::text, md5(i::text)::uuid FROM generate_series(1, 6) AS i;
		""")
		for _ in range(2):
			_alembic(url, "upgrade", "0022_person_links")
			assert _all_links(url) == LINKED
			_alembic(url, "downgrade", "0021_payments")
		assert _query(url, "SELECT count(*) FROM join_requests") == [(6,)]


def test_migration_links_last_of_answers_without_version():
	"""2026 年度のアンケートは版が NULL だった。同じ人が 2 回答えていても、最後の回答だけを結び付け、次のマイグレーションまで進める"""
	with _temporary_db() as url:
		_alembic(url, "upgrade", "0021_payments")
		_query(url, """
			INSERT INTO people (id) VALUES (md5('1')::uuid);
			INSERT INTO discord_accounts (discord_id, person_id) VALUES ('1', md5('1')::uuid);
			INSERT INTO student_profiles (id, discord_id, student_number, name, furigana, department, phone, email_aoyama)
				VALUES ('p1', '1', '1A126001', '見本', 'みほん', '学科', '000', 'm1@example.com');
			INSERT INTO member_survey_responses (id, profile_id, student_number) VALUES (1, 'p1', '1A126001'), (2, 'p1', '1A126001');
		""")
		_alembic(url, "upgrade", "head")
		assert _links(url, "member_survey_responses") == [("1", None), ("2", "1")]
		assert _query(url, "SELECT DISTINCT survey_version FROM member_survey_responses") == [("2026-v1",)]


def test_script_links_like_migration(db):  # noqa: F811
	"""マイグレーションからデプロイまでの間に、古いコードが書いた行"""
	_query(db, OLD_ROWS)
	assert script.run(apply=True)["records_linked"] == 8
	assert _all_links(db) == LINKED


def test_answer_before_profile_is_linked(db):  # noqa: F811
	register_pre_member("1", "P")
	first = _answer("1", "1 回目")
	assert _answer("1", "2 回目")["id"] == first["id"]
	_answer("1", "次の版", version="2028-v1")
	assert _answers(db) == [("1", "2027-v1", "2 回目"), ("1", "2028-v1", "次の版")]


def test_answers_without_person_are_not_merged(db):  # noqa: F811
	"""人のいないアカウントとサブアカウントの回答は、どの人にも結び付けず、上書きもしない"""
	_save({MEMBER: _add("1"), SUB: _add("2")}, {"2": "1"})
	_answer("1", "本人")
	for discord_id in ("2", "2", "3", None):
		_answer(discord_id, "結び付かない")
	assert _answers(db) == [("1", "2027-v1", "本人"), *[(None, "2027-v1", "結び付かない")] * 4]


def test_request_is_linked_when_member_registers(db):  # noqa: F811
	"""招待リンクで参加した人の申請は、本入会で大学メールを確認したときに結び付く"""
	request_id = _apply_and_verify()
	register_pre_member("1", "P")
	assert _links(db, "join_requests") == [(request_id, None)]
	_join(db, "1")
	assert _links(db, "join_requests") == [(request_id, "1")]
	assert _links(db, "student_profiles") == [("p1", "1")]
	assert [(row["discord_id"], row["form_type"]) for row in get_pre_member_list_with_users(include_joined=True)] == [
		("1", "aoyama-student"),
	]


def test_request_made_after_registration_is_linked_when_verified(db):  # noqa: F811
	register_pre_member("1", "P")
	_join(db, "1")
	request = create_join_request(MAIL.upper(), "見本", "aoyama-student", {})
	assert script.run(apply=False)["records_linked"] == 0
	create_otp_code(request["id"], hash_otp_code("123456"))
	verify_otp(request["id"], "123456")
	assert _links(db, "join_requests") == [(request["id"], "1")]


def test_records_follow_sub_account_to_owner(db):  # noqa: F811
	"""参加して申請とアンケートを出した後でサブアカウントになると、記録は持ち主に移る。同じ版の回答は持ち主のものを残す"""
	register_pre_member("1", "P")
	_join(db, "1")
	_answer("1", "持ち主")
	request_id = _apply_and_verify("other@example.com", "link")
	assert link_discord_account("link", "2")
	register_pre_member("2", "P")
	_answer("2", "サブ")
	_answer("2", "持ち主が答えていない版", version="2028-v1")
	create_invite("1", "hash")

	register_sub_account("hash", "2", AUDIT)

	assert _links(db, "join_requests") == [(request_id, "1")]
	assert _answers(db) == [("1", "2027-v1", "持ち主"), ("1", "2028-v1", "持ち主が答えていない版")]
	assert _query(db, "SELECT count(*) FROM people") == [(1,)]
