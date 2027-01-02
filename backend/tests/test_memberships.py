"""会員種別の履歴（memberships）と、新旧の権限の比較（#368）を、実際の PostgreSQL で確かめるテスト

MIGRATION_TEST_DATABASE_URL があるときだけ実行する（test_schema_from_alembic.py と同じ）。
どのテストも、終わったときに sync_people との食い違いが残っていないことを db フィクスチャで確認する。
"""

import os
from datetime import datetime

import psycopg
import pytest

from app.core.exceptions import MembershipAssignmentError
from app.db import connection, year_end_repository
from app.db.membership_history import JST, pre_member_expiry
from app.db.membership_repository import (
	add_to_member_list,
	cleanup_expired_pre_members,
	register_pre_member,
	set_admin_membership,
)
from app.db.otp_repository import create_join_request, create_otp_code, link_discord_account, verify_otp
from app.db.payment_repository import register_paid_invitation
from app.db.student_repository import create_otp_record, upsert_student_profile_and_promote, verify_otp_transactional
from app.db.sub_account_repository import create_invite, register_sub_account
from app.scripts import compare_app_roles, purge_withdrawn, sync_people
from app.utils.otp import hash_otp_code
from tests.test_people import (  # noqa: F401  （フィクスチャを含む）
	AUDIT, MEMBER, OBOG, PRE, SUB, _accounts, _add, _people, _remove, _save, _switch_with_cli, db, head_url,
)
from tests.test_schema_from_alembic import _alembic, _query, _temporary_db

pytestmark = pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="MIGRATION_TEST_DATABASE_URL が未設定")

MAIL = "a5826001@aoyama.ac.jp"
HISTORY = """
SELECT a.discord_id, m.status, m.source, m.end_reason FROM memberships m
LEFT JOIN discord_accounts a ON a.person_id = m.person_id AND a.account_type = 'main'
ORDER BY a.discord_id, m.started_at, m.ended_at NULLS LAST
"""
EXPIRY = """
SELECT to_char(m.expires_at AT TIME ZONE 'Asia/Tokyo', 'YYYY-MM-DD HH24:MI:SS') FROM memberships m WHERE m.ended_at IS NULL
"""


def _history(url):
	return _query(url, HISTORY)


def _differences():
	result = compare_app_roles.run()
	return result["differences"], result["expected_expired_pre_members"]


def _day(year, month, day):
	return datetime(year, month, day, 12, tzinfo=JST)


# --- 仮会員の期限 ---

@pytest.mark.parametrize("started_at, form_type, email, requested_at, expected", [
	pytest.param(_day(2026, 5, 1), "aoyama-student", MAIL, _day(2026, 5, 1), (2030, 3, 31), id="undergraduate"),
	pytest.param(_day(2026, 5, 1), "aoyama-student", " C5826001@AOYAMA.AC.JP ", None, (2028, 3, 31), id="master"),
	pytest.param(_day(2026, 5, 1), "aoyama-student", "d5826001@aoyama.ac.jp", None, (2029, 3, 31), id="doctor"),
	pytest.param(_day(2026, 5, 1), "aoyama-student", "a5821001@aoyama.ac.jp", None, (2027, 4, 30), id="over standard years"),
	pytest.param(_day(2026, 5, 1), "aoyama-student", "b5826001@aoyama.ac.jp", None, (2027, 4, 30), id="unknown course"),
	pytest.param(_day(2026, 5, 1), "aoyama-student", "sample@example.com", None, (2027, 4, 30), id="other address"),
	pytest.param(_day(2027, 2, 10), "prospective-student", "x@example.com", _day(2027, 2, 1), (2027, 4, 30), id="prospective"),
	pytest.param(_day(2027, 4, 5), "prospective-student", "x@example.com", _day(2027, 4, 5), (2027, 4, 30), id="prospective in April"),
	pytest.param(_day(2028, 2, 10), "prospective-student", "x@example.com", _day(2027, 2, 1), (2028, 4, 30), id="old request"),
	pytest.param(_day(2027, 3, 31), None, None, None, (2027, 4, 30), id="no request at year end"),
	pytest.param(_day(2027, 4, 1), None, None, None, (2028, 4, 30), id="no request at year start"),
])
def test_pre_member_expiry(started_at, form_type, email, requested_at, expected):
	expiry = pre_member_expiry(started_at, form_type, email, requested_at)
	assert expiry == datetime(*expected, 23, 59, 59, tzinfo=JST)


# --- 移行 ---

# 1: 会員・admin / 2: 1 のサブアカウント / 3: OB/OG / 4: 会員と OB/OG の両方 / 5〜9: 仮会員（申請なし・学部・博士・入学見込み・年数を超えた学部）
# 10: 前の本アカウント（former）/ 11: 申請が 2 件ある仮会員 / 12: 種別がない / 13: 人がいない admin
OLD_ROWS = """
INSERT INTO people (id) SELECT md5(i::text)::uuid FROM generate_series(1, 12) AS i;
INSERT INTO discord_accounts (discord_id, person_id, account_type, is_admin, joined_at)
	SELECT i::text, CASE i WHEN 2 THEN md5('1')::uuid WHEN 13 THEN NULL ELSE md5(i::text)::uuid END,
		CASE i WHEN 2 THEN 'sub' WHEN 10 THEN 'former' ELSE 'main' END, i IN (1, 13), now()
	FROM generate_series(1, 13) AS i;
INSERT INTO user_memberships (discord_id, membership_type, assigned_by, assigned_at, owner_discord_id) VALUES
	('1', 'member', '999', '2026-05-01T00:00:00Z', NULL), ('1', 'admin', NULL, '2026-05-01T00:00:00Z', NULL),
	('2', 'sub_user', '1', '2026-05-01T00:00:00Z', '1'), ('3', 'obog', NULL, NULL, NULL),
	('4', 'member', 'P', '2026-05-01T00:00:00Z', NULL), ('4', 'obog', NULL, '2025-05-01T00:00:00Z', NULL),
	('10', 'member', NULL, '2026-05-01T00:00:00Z', NULL), ('13', 'admin', NULL, '2026-05-01T00:00:00Z', NULL);
INSERT INTO user_memberships (discord_id, membership_type, assigned_by, assigned_at)
	SELECT i::text, 'pre_member', 'P', '2026-05-01T00:00:00Z' FROM unnest(ARRAY[5, 6, 7, 8, 9, 11]) AS i;
INSERT INTO join_requests (id, email, name, form_type, status, person_id, discord_id, discord_linked_at, created_at) VALUES
	('j6', 'A5826006@aoyama.ac.jp', '見本', 'aoyama-student', 'verified', md5('6')::uuid, '6', now(), '2026-04-20T00:00:00Z'),
	('j7', 'd5826007@aoyama.ac.jp', '見本', 'aoyama-student', 'verified', md5('7')::uuid, '7', now(), '2026-04-20T00:00:00Z'),
	('j8', 'm8@example.com', '見本', 'prospective-student', 'verified', md5('8')::uuid, '8', now(), '2027-03-31T16:00:00Z'),
	('j9', 'a5821009@aoyama.ac.jp', '見本', 'aoyama-student', 'verified', md5('9')::uuid, '9', now(), '2026-04-20T00:00:00Z'),
	('j11', 'a5825011@aoyama.ac.jp', '見本', 'aoyama-student', 'verified', md5('11')::uuid, '11', now(), '2026-04-20T00:00:00Z'),
	('j12', 'c5826011@aoyama.ac.jp', '見本', 'aoyama-student', 'verified', md5('11')::uuid, NULL, NULL, '2026-04-21T00:00:00Z');
"""
MIGRATED = [
	("1", "member", "999", None), ("3", "obog", None, None), ("4", "member", None, None),
	("5", "pre_member", None, "2027-04-30"), ("6", "pre_member", None, "2030-03-31"), ("7", "pre_member", None, "2029-03-31"),
	("8", "pre_member", None, "2027-04-30"), ("9", "pre_member", None, "2027-04-30"), ("11", "pre_member", None, "2029-03-31"),
]


def test_migration_fills_memberships_like_script(monkeypatch):
	with _temporary_db() as url:
		_alembic(url, "upgrade", "0023_request_columns")
		_query(url, OLD_ROWS)
		for _ in range(2):
			_alembic(url, "upgrade", "0024_memberships")
			assert _query(url, """
				SELECT a.discord_id, m.status, m.granted_by, to_char(m.expires_at AT TIME ZONE 'Asia/Tokyo', 'YYYY-MM-DD')
				FROM memberships m JOIN discord_accounts a ON a.person_id = m.person_id AND a.account_type = 'main'
				WHERE m.source = 'migration' AND m.ended_at IS NULL ORDER BY a.discord_id::int
			""") == MIGRATED
			assert _query(url, "SELECT count(*) FROM memberships") == [(len(MIGRATED),)]
			assert _query(url, "SELECT discord_id, app_role FROM account_app_roles ORDER BY discord_id::int") == [
				("1", "admin"), ("2", "sub_user"), ("3", "obog"), ("4", "member"), *[(str(i), "pre_member") for i in range(5, 10)],
				("10", "none"), ("11", "pre_member"), ("12", "none"), ("13", "admin"),
			]
			# マイグレーションの SQL と、Backend の計算が同じ結果になる（Backend は、最新のテーブルを使う）
			_alembic(url, "upgrade", "head")
			connection.dispose_pool()
			monkeypatch.setattr(connection, "DATABASE_URL", url)
			result = sync_people.run(apply=False)
			connection.dispose_pool()
			assert [result[key] for key in ("memberships_started", "memberships_ended", "expirations_changed")] == [0, 0, 0]
			_alembic(url, "downgrade", "0023_request_columns")


def test_script_applies_changes_made_by_old_code(db):  # noqa: F811
	register_pre_member("1", "P")
	_query(db, """
		UPDATE user_memberships SET membership_type = 'member', assigned_at = now();
		INSERT INTO user_memberships (discord_id, membership_type, assigned_at) VALUES ('2', 'pre_member', '2026-05-01T00:00:00Z');
	""")
	preview = sync_people.run(apply=False)
	assert (preview["memberships_started"], preview["memberships_ended"], preview["expirations_changed"]) == (2, 1, 1)
	assert _differences()[0] == {"member -> pre_member": ["1"], "pre_member -> none": ["2"]}
	assert compare_app_roles.main() == 1

	assert sync_people.run(apply=True) == preview
	assert _history(db) == [
		("1", "pre_member", "join", "sync"), ("1", "member", "sync", None), ("2", "pre_member", "sync", None),
	]
	assert _differences() == ({}, [])
	assert compare_app_roles.main() == 0


@pytest.mark.parametrize("sql", [
	pytest.param("INSERT INTO memberships (person_id, status, source) SELECT id, 'member', 'x' FROM people, generate_series(1, 2)", id="two active"),
	pytest.param("INSERT INTO memberships (person_id, status, source) SELECT id, 'sub_user', 'x' FROM people", id="status"),
	pytest.param("INSERT INTO memberships (person_id, status, source, expires_at) SELECT id, 'member', 'x', now() FROM people", id="expiry of member"),
	pytest.param("INSERT INTO memberships (person_id, status, source, ended_at) SELECT id, 'member', 'x', now() FROM people", id="no end reason"),
])
def test_invalid_rows_are_rejected(db, sql):  # noqa: F811
	register_paid_invitation("1")
	with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.UniqueViolation)):
		_query(db, sql)


# --- 種別を変える経路 ---

def _register_profile(url, discord_id):
	register_paid_invitation(discord_id, None, "999", AUDIT)
	create_otp_record(discord_id, MAIL, hash_otp_code("123456"), 10)
	verify_otp_transactional(discord_id, "123456")
	upsert_student_profile_and_promote(
		f"p{discord_id}", discord_id, "15826001", "見本", "みほん", "学科", "", "000", MAIL, [MEMBER],
		audit=AUDIT, pre_member_role_id=PRE, sub_user_role_ids=[SUB],
	)


def test_join_and_registration(db):  # noqa: F811
	register_pre_member("1", "P")
	register_pre_member("1", "P")
	assert _history(db) == [("1", "pre_member", "join", None)]
	assert _differences() == ({}, [])

	_register_profile(db, "1")
	assert _history(db) == [("1", "pre_member", "join", "registration"), ("1", "member", "registration", None)]
	assert _differences() == ({}, [])


def test_member_add_and_roles_save(db):  # noqa: F811
	register_pre_member("1", "P")
	add_to_member_list("1", "999", None, AUDIT)
	_save({MEMBER: _remove("1"), OBOG: _add("1")})
	_save({OBOG: _remove("1")})
	assert _history(db) == [
		("1", "pre_member", "join", "member_add"), ("1", "member", "member_add", "roles_save"), ("1", "obog", "roles_save", "roles_save"),
	]
	assert _query(db, "SELECT granted_by FROM memberships WHERE status <> 'pre_member'") == [("999",), ("999",)]
	assert _differences() == ({}, [])


def test_year_end_apply(db, monkeypatch):  # noqa: F811
	_save({MEMBER: _add("1")})
	monkeypatch.setattr(year_end_repository, "is_open", lambda closes_on: False)
	_query(db, """
		INSERT INTO year_end_rounds (fiscal_year, closes_on) VALUES (2026, '2027-03-20');
		INSERT INTO year_end_responses (fiscal_year, discord_id, kind, grade_before, answer, answered_at) VALUES (2026, '1', 'graduating', 4, 'graduate', now());
		INSERT INTO student_profiles (id, discord_id, student_number, name, furigana, department, phone, email_aoyama, grade)
			VALUES ('p1', '1', '15823001', '見本', 'みほん', '学科', '000', 'm1@example.com', 4);
	""")
	sync_people.run(apply=True)
	token = year_end_repository._plan_token([("1", year_end_repository.ACTION_OBOG, 4)])

	assert year_end_repository.apply_round(2026, token, AUDIT) == {"obog": 1, "grade_up": 0}
	assert _history(db) == [("1", "member", "roles_save", "year_end"), ("1", "obog", "year_end", None)]
	assert _differences() == ({}, [])


def _prepare_graduates(url, monkeypatch, *ids):
	"""卒業して抜ける会員を用意し、反映に使う plan_token を返す"""
	_save({MEMBER: _add(*ids)})
	monkeypatch.setattr(year_end_repository, "is_open", lambda closes_on: False)
	_query(url, "INSERT INTO year_end_rounds (fiscal_year, closes_on) VALUES (2026, '2027-03-20')")
	for i in ids:
		_query(url, f"""
			INSERT INTO year_end_responses (fiscal_year, discord_id, kind, grade_before, answer, answered_at)
				VALUES (2026, '{i}', 'graduating', 4, 'graduate', now());
			INSERT INTO student_profiles (id, discord_id, student_number, name, furigana, department, phone, email_aoyama, grade)
				VALUES ('p{i}', '{i}', '1582300{i}', '見本', 'みほん', '学科', '000', 'm{i}@example.com', 4);
		""")
	sync_people.run(apply=True)
	return year_end_repository._plan_token([(i, year_end_repository.ACTION_OBOG, 4) for i in ids])


@pytest.mark.parametrize("leftover", [
	pytest.param(f"INSERT INTO role_member_assignments VALUES ('{PRE}', '2')", id="assignment"),
	pytest.param("INSERT INTO user_memberships (discord_id, membership_type) VALUES ('2', 'pre_member')", id="row"),
])
def test_year_end_apply_removes_leftover_pre_member(db, monkeypatch, leftover):  # noqa: F811
	"""仮会員の割当か行が残っている人がいても、全員の反映が失敗しない"""
	token = _prepare_graduates(db, monkeypatch, "1", "2")
	_query(db, leftover)

	assert year_end_repository.apply_round(2026, token, AUDIT) == {"obog": 2, "grade_up": 0}
	assert _query(db, "SELECT discord_id, membership_type FROM user_memberships ORDER BY 1") == [("1", "obog"), ("2", "obog")]
	assert _query(db, "SELECT user_id, role_id FROM role_member_assignments ORDER BY 1") == [("1", OBOG), ("2", OBOG)]
	assert _differences() == ({}, [])


def test_year_end_apply_tells_who_is_also_sub_account(db, monkeypatch):  # noqa: F811
	"""サブアカウントは持ち主との関係があるため自動では外さず、だれが原因かを示して、何も変えない"""
	token = _prepare_graduates(db, monkeypatch, "1", "2")
	_query(db, f"INSERT INTO role_member_assignments VALUES ('{SUB}', '2')")

	with pytest.raises(MembershipAssignmentError) as error:
		year_end_repository.apply_round(2026, token, AUDIT)
	assert error.value.discord_id == "2"
	assert _query(db, "SELECT DISTINCT membership_type FROM user_memberships") == [("member",)]
	assert _query(db, "SELECT count(applied_at) FROM year_end_responses") == [(0,)]


def test_expiry_and_return(db):  # noqa: F811
	register_pre_member("1", "P")
	_query(db, "UPDATE user_memberships SET assigned_at = '2020-04-01'; UPDATE memberships SET started_at = '2020-04-01', expires_at = NULL")
	sync_people.run(apply=True)
	# 新しい権限は、期限が切れた時点でなくなる。1 日 1 回の処理がまだ外していない間の差は、意図した差とする
	assert _differences() == ({}, ["1"])
	assert compare_app_roles.main() == 0

	cleanup_expired_pre_members()
	register_pre_member("1", "P")
	assert _history(db) == [("1", "pre_member", "join", "expired"), ("1", "pre_member", "join", None)]
	assert _differences() == ({}, [])


def _pre_member(url, discord_id, *, expires_at=None, started_at=None, assigned_by="P", form_type=None, email=MAIL, requested_at=None):
	"""仮会員を作る。form_type があれば、申請と結び付けて期限を計算し直す"""
	register_pre_member(discord_id, assigned_by)
	if started_at:
		_query(url, f"""
			UPDATE user_memberships SET assigned_at = '{started_at}' WHERE discord_id = '{discord_id}';
			UPDATE memberships SET started_at = '{started_at}', expires_at = NULL
				WHERE person_id = (SELECT person_id FROM discord_accounts WHERE discord_id = '{discord_id}');
		""")
	if form_type:
		_query(url, f"""
			INSERT INTO join_requests (id, email, name, form_type, status, discord_id, discord_linked_at, created_at)
			VALUES ('j{discord_id}', '{email}', '見本', '{form_type}', 'verified', '{discord_id}', now(), '{requested_at or "2026-04-20T00:00:00Z"}')
		""")
	sync_people.run(apply=True)
	if expires_at:
		_query(url, f"""
			UPDATE memberships SET expires_at = {expires_at}
				WHERE person_id = (SELECT person_id FROM discord_accounts WHERE discord_id = '{discord_id}');
		""")


def _pre_members(url):
	"""仮会員の行がある人と、pre-member ロールの割当がある人"""
	return (
		[row[0] for row in _query(url, "SELECT discord_id FROM user_memberships WHERE membership_type = 'pre_member' ORDER BY 1")],
		[row[0] for row in _query(url, f"SELECT user_id FROM role_member_assignments WHERE role_id = '{PRE}' ORDER BY 1")],
	)


def test_cleanup_uses_expiry_of_each_type(db):  # noqa: F811
	"""登録した年度の翌年度の 4 月 30 日を過ぎていても、在学生は卒業予定年まで外さない（#426）"""
	_pre_member(db, "1", started_at="2020-05-01")
	# 学生番号の入学年度（2099 年度）から計算する。標準の年数を過ぎた人は、登録した年度から計算する
	_pre_member(db, "2", started_at="2020-05-01", form_type="aoyama-student", email="a5899001@aoyama.ac.jp")
	_pre_member(db, "3", started_at="2020-05-01", form_type="aoyama-student", email="a5815001@aoyama.ac.jp")
	# 4 月 1〜5 日の登録は、翌年ではなく、申請した年の 4 月 30 日
	year = datetime.now(JST).year
	_pre_member(
		db, "4", started_at=f"{year - 1}-04-03", form_type="prospective-student", email="x@example.com", requested_at=f"{year - 1}-04-03",
	)

	assert cleanup_expired_pre_members() == {"removed": 3}
	assert _pre_members(db) == (["2"], ["2"])
	assert cleanup_expired_pre_members() == {"removed": 0}


def test_cleanup_removes_only_after_expiry(db):  # noqa: F811
	_pre_member(db, "1", expires_at="now() - interval '1 second'")
	_pre_member(db, "2", expires_at="now() + interval '1 minute'")
	assert cleanup_expired_pre_members() == {"removed": 1}
	assert _pre_members(db) == (["2"], ["2"])


def test_cleanup_ignores_source_and_payment(db):  # noqa: F811
	"""参加した経路（assigned_by）が分からない人も、支払い済みの人も外す。支払いの記録は残す"""
	_pre_member(db, "1", assigned_by=None, expires_at="'2021-04-30'")
	register_paid_invitation("1", None, "999", AUDIT)
	_query(db, "INSERT INTO role_member_assignments VALUES ('r-other', '1')")

	assert cleanup_expired_pre_members(AUDIT) == {"removed": 1}
	assert _query(db, "SELECT role_id FROM role_member_assignments WHERE user_id = '1'") == [("r-other",)]
	assert _query(db, "SELECT count(*) FROM payments WHERE voided_at IS NULL") == [(1,)]
	assert _history(db) == [("1", "pre_member", "join", "expired")]
	assert _query(db, "SELECT count(withdrawn_at) FROM people") == [(1,)]
	assert _query(db, "SELECT discord_id, source_flow, expired_at::date::text FROM pre_member_removal_log") == [("1", None, "2021-04-30")]
	assert _query(db, f"""
		SELECT target_type, target_id, after->'removed' FROM role_audit_logs
		WHERE operation = '{AUDIT.operation}' AND after ? 'removed' ORDER BY target_type
	""") == [("member_roles", "1", [PRE]), ("membership", "1", ["pre_member"])]
	assert _differences() == ({}, [])


def test_cleanup_keeps_others(db):  # noqa: F811
	"""会員と、管理者の行は変えない。管理者でもある仮会員は、仮会員の行だけを外す"""
	_save({MEMBER: _add("1")})
	_pre_member(db, "2", expires_at="'2021-04-30'")
	set_admin_membership("2", True)
	assert cleanup_expired_pre_members() == {"removed": 1}
	assert _query(db, "SELECT discord_id, membership_type FROM user_memberships ORDER BY 1") == [("1", "member"), ("2", "admin")]


def test_sub_account_history_moves_to_owner(db):  # noqa: F811
	_save({MEMBER: _add("1")})
	register_pre_member("2", "P")
	create_invite("1", "hash")
	register_sub_account("hash", "2", AUDIT)
	assert sorted(_history(db)) == [("1", "member", "roles_save", None), ("1", "pre_member", "join", "sub_account")]
	assert _people(db) == (1, 0)
	assert _differences() == ({}, [])

	# 持ち主が会員でなくなると、サブアカウントの権限もなくなる
	_save({MEMBER: _remove("1")})
	assert _query(db, "SELECT DISTINCT app_role FROM account_app_roles") == [("none",)]
	assert _differences() == ({}, [])


def test_dev_switcher_and_admin(db):  # noqa: F811
	register_pre_member("1", "P")
	for role in ("member", "member", "none", "obog"):
		_switch_with_cli(db, "1", role)
		assert _differences() == ({}, [])
	set_admin_membership("1", True)
	assert _query(db, "SELECT app_role FROM account_app_roles") == [("admin",)]
	assert [row[:2] for row in _history(db)] == [("1", "pre_member"), ("1", "member"), ("1", "obog")]


SWITCHED_ROWS = """
SELECT (SELECT json_agg(m ORDER BY m.discord_id, m.membership_type) FROM user_memberships m WHERE m.membership_type <> 'admin')::text,
	(SELECT json_agg(m ORDER BY m.id) FROM memberships m)::text, (SELECT json_agg(p ORDER BY p.id) FROM payments p)::text,
	(SELECT json_agg(p ORDER BY p.id) FROM people p)::text
"""


@pytest.mark.parametrize("role", ["member", "obog", "pre_member", "pre_member+paid"])
def test_dev_cli_to_admin_keeps_other_records(db, role):  # noqa: F811
	"""コマンドで admin にして戻すと、種別・支払い・履歴が元のまま残る（#471）"""
	_switch_with_cli(db, "1", role)
	if role in ("member", "obog"):
		register_paid_invitation("1", None, "999", AUDIT)
	before = _query(db, SWITCHED_ROWS)
	_switch_with_cli(db, "1", "admin", sync=False)
	assert _query(db, SWITCHED_ROWS) == before
	assert _query(db, "SELECT count(*) FROM user_memberships WHERE membership_type = 'admin'") == [(1,)]
	_switch_with_cli(db, "1", role, sync=False)
	assert _query(db, SWITCHED_ROWS) == before
	assert _query(db, "SELECT count(*) FROM user_memberships") == [(1,)]
	sync_people.run(apply=True)
	assert _query(db, SWITCHED_ROWS) == before


def test_dev_cli_admin_removed_by_bot_leaves_member(db):  # noqa: F811
	"""admin の間に Bot の照合で admin が外れても、会員・支払い・サブアカウントが残り、member を選び直しても変わらない（#471）"""
	_save({MEMBER: _add("1"), SUB: _add("2")}, {"2": "1"})
	register_paid_invitation("1", None, "999", AUDIT)
	before = _query(db, SWITCHED_ROWS)
	_switch_with_cli(db, "1", "admin")
	set_admin_membership("1", False)
	assert _query(db, SWITCHED_ROWS) == before
	_switch_with_cli(db, "1", "member")
	assert _query(db, SWITCHED_ROWS) == before
	assert _differences() == ({}, [])


def test_dev_cli_from_admin_to_other_role(db):  # noqa: F811
	"""admin から、元の種別とは別の種別にするときは、今までどおり置き換える"""
	_switch_with_cli(db, "1", "member")
	register_paid_invitation("1", None, "999", AUDIT)
	_switch_with_cli(db, "1", "admin")
	_switch_with_cli(db, "1", "obog")
	assert _query(db, "SELECT membership_type FROM user_memberships") == [("obog",)]
	assert _query(db, "SELECT count(*) FROM payments WHERE voided_at IS NULL") == [(0,)]


def test_dev_cli_pre_member_from_admin_follows_paid_choice(db):  # noqa: F811
	_switch_with_cli(db, "1", "pre_member+paid")
	_switch_with_cli(db, "1", "admin")
	_switch_with_cli(db, "1", "pre_member")
	assert _query(db, "SELECT count(*) FROM payments WHERE voided_at IS NULL") == [(0,)]


def test_membership_started_while_waiting_can_be_ended(db):  # noqa: F811
	"""先に始まったトランザクションが、待っている間に始まった行を終えても、終わりが始まりより前にならない"""
	register_pre_member("1", "P")
	_query(db, "UPDATE memberships SET started_at = now() + interval '1 minute'")
	_save({PRE: _remove("1")})
	assert _query(db, "SELECT ended_at = started_at FROM memberships") == [(True,)]


# --- 1 人 1 種別（#368） ---

@pytest.mark.parametrize("first, second", [
	(MEMBER, OBOG), (OBOG, MEMBER), (OBOG, PRE), (PRE, OBOG), (OBOG, SUB), (MEMBER, PRE), (MEMBER, SUB),
])
def test_two_types_cannot_be_saved(db, first, second):  # noqa: F811
	_save({MEMBER: _add("9")})
	_save({first: _add("1")})
	with pytest.raises(MembershipAssignmentError) as error:
		_save({second: _add("1")}, {"1": "9"})
	assert error.value.reason == MembershipAssignmentError.EXCLUSIVE


def test_obog_stays_obog_on_return_and_can_be_member_again(db):  # noqa: F811
	_save({OBOG: _add("1")})

	result = register_pre_member("1", "P")

	assert (result["created"], result["membership_type"]) == (False, "obog")
	assert _accounts(db)["1"] == ("main", "1", "in")
	assert _query(db, "SELECT role_id FROM role_member_assignments") == [(OBOG,)]

	_save({OBOG: _remove("1"), MEMBER: _add("1")})
	assert _history(db) == [("1", "obog", "roles_save", "roles_save"), ("1", "member", "roles_save", None)]


# --- 期限の計算し直し ---

def _verified_request(email, form_type, link_hash=None):
	request = create_join_request(email, "見本", form_type, {})
	create_otp_code(request["id"], hash_otp_code("123456"))
	verify_otp(request["id"], "123456", link_hash)
	return request["id"]


def test_expiry_follows_request_linked_later(db):  # noqa: F811
	register_pre_member("1", "P")
	_query(db, "UPDATE user_memberships SET assigned_at = '2026-05-01T00:00:00Z'; UPDATE memberships SET started_at = '2026-05-01T00:00:00Z', expires_at = NULL")
	sync_people.run(apply=True)
	assert _query(db, EXPIRY) == [("2027-04-30 23:59:59",)]

	request_id = _verified_request(MAIL, "aoyama-student", "hash")
	assert link_discord_account("hash", "1")
	assert _query(db, EXPIRY) == [("2030-03-31 23:59:59",)]

	# 申請し直して区分が変わったとき
	_query(db, f"UPDATE join_requests SET form_type = 'prospective-student', created_at = '2027-02-10T00:00:00Z' WHERE id = '{request_id}'")
	create_otp_code(request_id, hash_otp_code("654321"))
	verify_otp(request_id, "654321")
	assert _query(db, EXPIRY) == [("2027-04-30 23:59:59",)]


def test_expiry_is_kept_after_request_is_deleted(db):  # noqa: F811
	register_pre_member("1", "P")
	_query(db, "UPDATE user_memberships SET assigned_at = '2026-05-01T00:00:00Z'; UPDATE memberships SET started_at = '2026-05-01T00:00:00Z'")
	_verified_request(MAIL, "aoyama-student", "hash")
	link_discord_account("hash", "1")
	_query(db, "DELETE FROM join_requests")

	register_pre_member("1", "P")

	assert _query(db, EXPIRY) == [("2030-03-31 23:59:59",)]


# --- 退会した人の削除（#428） ---

def test_purge_removes_history_and_granted_by(db):  # noqa: F811
	_save({MEMBER: _add("1", "2")})
	_query(db, "UPDATE user_memberships SET assigned_by = '1' WHERE discord_id = '2'; UPDATE memberships SET granted_by = '1'")
	_save({MEMBER: _remove("1")})
	_query(db, "UPDATE people SET withdrawn_at = '2020-05-01' WHERE withdrawn_at IS NOT NULL")

	assert purge_withdrawn.main(["--apply", "--summary-saved"]) == 0

	assert _history(db) == [("2", "member", "roles_save", None)]
	assert _query(db, "SELECT granted_by FROM memberships") == [(None,)]
