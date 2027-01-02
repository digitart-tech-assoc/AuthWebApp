"""退会・失効した人の情報の削除（app.scripts.purge_withdrawn）を、実際の PostgreSQL で確かめるテスト（#428）

MIGRATION_TEST_DATABASE_URL があるときだけ実行する（test_schema_from_alembic.py と同じ）。
どのテストも、終わったときに sync_people との食い違いが残っていないことを db フィクスチャで確認する。
"""

import json
import os
from datetime import datetime

import pytest

from app.core.grade import JST
from app.db import purge_repository
from app.scripts import purge_withdrawn as script
from app.scripts import sync_people
from tests.test_people import db, head_url  # noqa: F401  （フィクスチャ）
from tests.test_schema_from_alembic import _query

pytestmark = pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="MIGRATION_TEST_DATABASE_URL が未設定")

# Supabase の auth スキーマのうち、削除に関わる列だけ
AUTH_SCHEMA = """
CREATE SCHEMA auth;
CREATE TABLE auth.users (id UUID PRIMARY KEY);
CREATE TABLE auth.identities (user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE, provider TEXT, provider_id TEXT);
"""

# 登録情報のテーブルと、Discord ID の列
REGISTRATION = {
	"student_profiles": "discord_id",
	"join_requests": "discord_id",
	"otp_records": "discord_id",
	"year_end_responses": "discord_id",
	"pre_member_removal_log": "discord_id",
	"dev_trial_snapshots": "discord_id",
	"users": "discord_id",
	"sub_account_invites": "issuer_discord_id",
}
# 申請の認証コードと、人の認証コード（#367）
VERIFICATIONS = {"request_verification", "person_verification"}


def _uuid(discord_id):
	return f"00000000-0000-0000-0000-{int(discord_id):012d}"


@pytest.fixture
def auth(db):  # noqa: F811
	_query(db, AUTH_SCHEMA)
	yield db
	_query(db, "DROP SCHEMA auth CASCADE")


def _add_person(url, i, *, days=None, in_server=False, membership=None):
	"""すべてのテーブルに情報がある人を作る。days は退会してからの日数（None なら退会していない）"""
	_query(url, f"""
		INSERT INTO user_memberships (discord_id, membership_type) VALUES ('{i}', 'member');
		INSERT INTO student_profiles
			(id, discord_id, student_number, name, furigana, department, phone, email_aoyama, email_verified)
			VALUES ('prof-{i}', '{i}', '1A12600{i}', '見本', 'みほん', '学科', '000', 'mail-{i}@example.com', TRUE);
		INSERT INTO join_requests (id, email, name, form_type, discord_id, updated_at) VALUES
			('linked-{i}', 'other-{i}@example.com', '見本', 'aoyama-student', '{i}', now() - interval '9 years'),
			('by-mail-{i}', 'MAIL-{i}@example.com', '見本', 'aoyama-student', NULL, now() - interval '9 years');
		INSERT INTO otp_codes (id, join_request_id, code_hash, expires_at) VALUES ('code-{i}', 'by-mail-{i}', 'x', now());
		INSERT INTO member_survey_responses (id, profile_id, student_number, survey_version, answers) VALUES
			({i}1, 'prof-{i}', '', '2026-v1', '{{}}'), ({i}2, NULL, '1A12600{i}', '2027-v1', '{{}}');
		INSERT INTO otp_records (id, discord_id, email_aoyama, code, expires_at)
			VALUES ('otp-{i}', '{i}', 'mail-{i}@example.com', 'x', now());
		INSERT INTO year_end_responses (fiscal_year, discord_id) VALUES (2025, '{i}');
		INSERT INTO sub_account_invites (token_hash, issuer_discord_id, expires_at) VALUES ('token-{i}', '{i}', now());
		INSERT INTO pre_member_removal_log (discord_id) VALUES ('{i}');
		INSERT INTO dev_trial_snapshots (discord_id, guild_id, discord_role_ids, records) VALUES ('{i}', 'g', '{{}}', '{{}}');
		INSERT INTO users (user_id, discord_id) VALUES ('{_uuid(i)}', '{i}');
		INSERT INTO paid_invitations (discord_id, note, assigned_by) VALUES ('{i}', 'メモ', '{i}');
		INSERT INTO role_member_assignments VALUES ('r-member', '{i}');
	""")
	if _query(url, "SELECT to_regclass('auth.users') IS NOT NULL")[0][0]:
		_query(url, f"""
			INSERT INTO auth.users VALUES ('{_uuid(i)}');
			INSERT INTO auth.identities VALUES ('{_uuid(i)}', 'discord', '{i}');
		""")
	sync_people.run(apply=True)
	_query(url, f"""
		INSERT INTO email_verifications (join_request_id, email, code_hash, expires_at) VALUES ('by-mail-{i}', 'by-mail-{i}', 'x', now());
		INSERT INTO email_verifications (person_id, email, code_hash, expires_at)
			SELECT person_id, 'mail-{i}@example.com', 'x', now() FROM discord_accounts WHERE discord_id = '{i}';
	""")
	left_at = "NULL" if in_server else "now() - interval '9 years'"
	_query(url, f"""
		UPDATE discord_accounts SET username = 'name', display_name = 'display', avatar = 'avatar',
			joined_at = now() - interval '10 years', left_at = {left_at} WHERE discord_id = '{i}';
	""")
	if in_server:
		_query(url, f"INSERT INTO guild_members (user_id, username, display_name, avatar) VALUES ('{i}', 'name', 'display', 'avatar')")
	if days is not None:
		_query(url, f"""
			DELETE FROM user_memberships WHERE discord_id = '{i}';
			UPDATE people SET withdrawn_at = now() - interval '{days} days'
				WHERE id = (SELECT person_id FROM discord_accounts WHERE discord_id = '{i}');
		""")
		if membership:
			_query(url, f"INSERT INTO user_memberships (discord_id, membership_type) VALUES ('{i}', '{membership}')")
		sync_people.run(apply=True)


def _registration(url, i):
	"""その人の登録情報が残っているテーブル"""
	left = {
		table for table, column in REGISTRATION.items()
		if _query(url, f"SELECT 1 FROM {table} WHERE {column} = '{i}'")
	}
	if _query(url, f"SELECT 1 FROM join_requests WHERE id = 'by-mail-{i}'"):
		left.add("join_requests_by_mail")
	if _query(url, f"SELECT 1 FROM otp_codes WHERE id = 'code-{i}'"):
		left.add("otp_codes")
	if _query(url, f"SELECT 1 FROM email_verifications WHERE email = 'by-mail-{i}'"):
		left.add("request_verification")
	if _query(url, f"SELECT 1 FROM email_verifications WHERE email = 'mail-{i}@example.com'"):
		left.add("person_verification")
	left |= {f"survey-{row[0]}" for row in _query(url, f"SELECT id FROM member_survey_responses WHERE id IN ({i}1, {i}2)")}
	return left


def _all(i):
	return {*REGISTRATION, "join_requests_by_mail", "otp_codes", *VERIFICATIONS, f"survey-{i}1", f"survey-{i}2"}


def _account(url, i):
	rows = _query(url, f"SELECT username, display_name, avatar FROM discord_accounts WHERE discord_id = '{i}'")
	return rows[0] if rows else None


def _dump(url):
	"""全テーブルの内容（変わっていないことの確認用）"""
	tables = _query(url, "SELECT schemaname, tablename FROM pg_tables WHERE schemaname IN ('public', 'auth') ORDER BY 1, 2")
	return {t: _query(url, f"SELECT t::text FROM {s}.{t} t ORDER BY 1") for s, t in tables}


def _main(capsys, *args):
	capsys.readouterr()
	code = script.main(list(args))
	return code, json.loads(capsys.readouterr().out)


NAMES = ("name", "display", "avatar")


def test_only_expired_people_are_purged(auth, capsys):
	_add_person(auth, 1, days=15)
	_add_person(auth, 2, days=13)
	_add_person(auth, 3)
	before = _dump(auth)

	code, preview = _main(capsys)
	assert (code, preview["mode"], preview["people"], preview["waiting"], preview["purged"]) == (0, "dry-run", 1, 1, 1)
	assert _dump(auth) == before

	code, output = _main(capsys, "--apply", "--summary-saved")
	assert code == 0
	assert output["rows"] == preview["rows"]
	assert _registration(auth, 1) == set()
	assert _account(auth, 1) == (None, None, None)
	assert _query(auth, "SELECT 1 FROM role_member_assignments WHERE user_id = '1'") == []
	for i in (2, 3):
		assert _registration(auth, i) == _all(i)
		assert _account(auth, i) == NAMES
	assert _query(auth, "SELECT id::text FROM auth.users ORDER BY 1") == [(_uuid(2),), (_uuid(3),)]
	assert _query(auth, "SELECT provider_id FROM auth.identities ORDER BY 1") == [("2",), ("3",)]
	# 支払いの記録と Discord ID は残し、メモだけを消す
	assert _query(auth, """
		SELECT a.discord_id, p.note, o.note FROM payments p JOIN discord_accounts a USING (person_id)
		JOIN paid_invitations o ON o.discord_id = a.discord_id ORDER BY 1
	""") == [("1", None, None), ("2", "メモ", "メモ"), ("3", "メモ", "メモ")]

	# もう一度実行しても、消すものはない
	assert _main(capsys, "--apply")[1]["rows"] == {}


def test_works_without_auth_schema(db, capsys):  # noqa: F811
	_add_person(db, 1, days=15)
	assert _main(capsys, "--apply", "--summary-saved")[0] == 0
	assert _registration(db, 1) == set()


def test_requests_are_not_deleted_before_summary(auth, capsys):
	_add_person(auth, 1, days=15)
	before = _dump(auth)
	for args in ((), ("--discord-id", "1")):
		code, output = _main(capsys, "--apply", *args)
		assert (code, output["mode"], output["join_requests"]) == (1, "refused", 2)
		assert _dump(auth) == before


@pytest.mark.parametrize("args", [(), ("--discord-id", "1")])
def test_failed_check_does_not_delete_requests(auth, capsys, monkeypatch, args):
	"""事前の確認だけが失敗しても、申請がないとは見なさず、何も消さない"""
	_add_person(auth, 1, days=15)
	before = _dump(auth)
	original = purge_repository._purge_names
	calls = []

	def fail_once(cur, ids, counts):
		calls.append(ids)
		if len(calls) == 1:
			raise RuntimeError("見本の氏名")
		original(cur, ids, counts)

	monkeypatch.setattr(purge_repository, "_purge_names", fail_once)
	code, output = _main(capsys, "--apply", *args)
	assert (code, output["mode"], len(calls)) == (1, "refused", 1)
	assert "見本" not in json.dumps(output, ensure_ascii=False)
	assert _dump(auth) == before


def test_payments_must_be_imported_first(auth, capsys):
	_query(auth, "INSERT INTO paid_invitations (discord_id) VALUES ('1')")
	code, output = _main(capsys, "--apply", "--summary-saved")
	assert (code, output["mode"]) == (1, "refused")
	assert _query(auth, "SELECT count(*) FROM paid_invitations") == [(1,)]
	sync_people.run(apply=True)


def test_person_with_membership_is_kept(auth, capsys):
	"""admin だけの人は withdrawn_at が残る。会員種別がある間は消さない"""
	_add_person(auth, 1, days=15, membership="admin")
	code, output = _main(capsys, "--apply", "--summary-saved")
	assert (code, output["purged"], output["has_membership"]) == (0, 0, ["1"])
	assert _registration(auth, 1) == _all(1)


def test_person_in_server_keeps_name(auth, capsys):
	"""次の「Discord から同期」で戻るため、名前と割当は残して Discord ID を知らせる"""
	_add_person(auth, 1, days=365 * 7, in_server=True)
	output = _main(capsys, "--apply", "--summary-saved")[1]
	assert output["still_in_server"] == ["1"]
	assert _registration(auth, 1) == set()
	assert _account(auth, 1) == NAMES


def test_information_of_others_is_kept(auth, capsys):
	"""ほかの人が登録しているメール、確認していないメールと学生番号、退会後に出し直した申請は消さない"""
	_add_person(auth, 1, days=15)
	_add_person(auth, 2)
	_add_person(auth, 3, days=15)
	_add_person(auth, 4, days=15)
	_query(auth, """
		UPDATE student_profiles SET email_aoyama = 'mail-1@example.com' WHERE discord_id = '2';
		UPDATE student_profiles SET email_verified = FALSE WHERE discord_id = '3';
		UPDATE join_requests SET updated_at = now() WHERE id = 'linked-4';
		INSERT INTO member_survey_responses (id, student_number, survey_version, answers) VALUES (99, '', '2026-v1', '{}');
	""")
	assert _main(capsys, "--apply", "--summary-saved")[0] == 0
	assert _registration(auth, 1) == {"join_requests_by_mail", "otp_codes", "request_verification"}
	assert _registration(auth, 3) == {"join_requests_by_mail", "otp_codes", "request_verification", "survey-32"}
	assert _registration(auth, 4) == {"join_requests"}
	assert _query(auth, "SELECT count(*) FROM member_survey_responses WHERE id = 99") == [(1,)]


def test_request_with_verified_mail_is_deleted(auth, capsys):
	"""プロフィールがなくても、認証コードで確認した大学メールの申請は消す（#367）。確認していないメールの申請は残す"""
	for i in (1, 2):
		_add_person(auth, i, days=15)
	_query(auth, """
		DELETE FROM student_profiles;
		UPDATE email_verifications SET verified_at = now() WHERE person_id IS NOT NULL AND email = 'mail-1@example.com';
	""")
	assert _main(capsys, "--apply", "--summary-saved")[0] == 0
	assert "join_requests_by_mail" not in _registration(auth, 1)
	assert "join_requests_by_mail" in _registration(auth, 2)


def test_released_sub_account_is_deleted(auth, capsys):
	_query(auth, f"""
		INSERT INTO guild_members (user_id, username) VALUES ('7', 'in-server');
		INSERT INTO users (user_id, discord_id) VALUES ('{_uuid(5)}', '5'), ('{_uuid(6)}', '6'), ('{_uuid(7)}', '7');
		INSERT INTO auth.users SELECT user_id::uuid FROM users;
		INSERT INTO user_memberships (discord_id, membership_type) VALUES ('8', 'admin');
	""")
	sync_people.run(apply=True)
	_query(auth, """
		UPDATE discord_accounts SET username = 'name', joined_at = now() - interval '1 year',
			left_at = now() - CASE discord_id WHEN '6' THEN interval '13 days' ELSE interval '15 days' END
		WHERE discord_id <> '7'
	""")
	output = _main(capsys, "--apply")[1]
	assert (output["accounts_without_person"], output["purged"]) == (1, 1)
	assert _query(auth, "SELECT discord_id FROM discord_accounts ORDER BY 1") == [("6",), ("7",), ("8",)]
	assert _query(auth, "SELECT discord_id FROM users ORDER BY 1") == [("6",), ("7",)]
	assert _query(auth, "SELECT count(*) FROM auth.users") == [(2,)]


def test_records_linked_to_person_are_purged(auth, capsys):
	"""プロフィールの ID も学生番号もない回答と、今のメールと違う申請は、人との結び付きで見つける（#366）"""
	_add_person(auth, 1, days=15)
	_add_person(auth, 2)
	_query(auth, """
		INSERT INTO member_survey_responses (id, student_number, person_id, survey_version, answers)
			SELECT 90 + discord_id::int, '', person_id, '2028-v1', '{}' FROM discord_accounts;
		INSERT INTO join_requests (id, email, name, form_type, person_id, updated_at)
			SELECT 'old-mail-' || discord_id, 'old-' || discord_id || '@example.com', '見本', 'aoyama-student', person_id,
				now() - interval '9 years' FROM discord_accounts;
	""")
	assert _main(capsys, "--apply", "--summary-saved")[0] == 0
	assert _query(auth, "SELECT id FROM member_survey_responses WHERE id > 90") == [(92,)]
	assert _query(auth, "SELECT id FROM join_requests WHERE id LIKE 'old-mail-%'") == [("old-mail-2",)]


def test_account_is_kept_while_new_request_remains(auth, capsys):
	"""保存期限を過ぎていても、出し直した申請が残っている間は Discord ID を消さない"""
	_add_person(auth, 1, days=365 * 7)
	_query(auth, "UPDATE join_requests SET updated_at = now() WHERE id = 'linked-1'")
	assert _main(capsys, "--apply", "--summary-saved")[0] == 0
	assert _registration(auth, 1) == {"join_requests"}
	assert _account(auth, 1) == (None, None, None)


@pytest.mark.parametrize("withdrawn, now, expected", [
	# 2026 年度の最初と最後の日に退会した人は、どちらも 2031 年 3 月 31 日まで残す
	((2026, 4, 1), (2031, 3, 31, 23, 59), False),
	((2026, 4, 1), (2031, 4, 1), True),
	((2027, 3, 31), (2031, 3, 31, 23, 59), False),
	((2027, 3, 31), (2031, 4, 1), True),
	((2027, 4, 1), (2031, 4, 1), False),
])
def test_retention_ends_four_years_after_fiscal_year(withdrawn, now, expected):
	assert purge_repository.is_retention_over(datetime(*withdrawn, tzinfo=JST), datetime(*now, tzinfo=JST)) is expected


def test_discord_id_is_deleted_after_retention(auth, capsys):
	"""支払いの記録は、どのアカウントとも結び付かない形で残る。管理者として残した ID も消す"""
	_add_person(auth, 1, days=365 * 7)
	_add_person(auth, 2)
	_query(auth, """
		UPDATE payments SET recorded_by = '1';
		UPDATE paid_invitations SET assigned_by = '1';
		UPDATE user_memberships SET assigned_by = '1';
		INSERT INTO year_end_rounds (fiscal_year, closes_on, started_by) VALUES (2025, '2026-03-31', '1');
	""")
	assert _main(capsys, "--apply", "--summary-saved")[0] == 0
	assert _account(auth, 1) is None
	assert _query(auth, "SELECT count(*), count(recorded_by) FROM payments") == [(2, 0)]
	assert _query(auth, "SELECT count(*) FROM people") == [(2,)]
	assert _query(auth, "SELECT discord_id, assigned_by FROM paid_invitations") == [("2", "deleted")]
	assert _query(auth, "SELECT assigned_by FROM user_memberships") == [(None,)]
	assert _query(auth, "SELECT started_by FROM year_end_rounds") == [(None,)]
	# 支払いの行は 2 件あるので、消えた人の分も残っている
	assert _query(auth, "SELECT count(*) FROM payments p WHERE NOT EXISTS (SELECT 1 FROM discord_accounts a WHERE a.person_id = p.person_id)") == [(1,)]


def test_request_from_person_does_not_wait(auth, capsys):
	_add_person(auth, 1, days=1)
	_add_person(auth, 2, days=1)
	before = _dump(auth)
	assert _main(capsys, "--discord-id", "1")[0] == 0
	assert _dump(auth) == before

	code, output = _main(capsys, "--apply", "--summary-saved", "--discord-id", "1")
	assert (code, output["accounts"]) == (0, ["1"])
	assert _registration(auth, 1) == set()
	assert _account(auth, 1) is None
	assert _registration(auth, 2) == _all(2)
	assert _query(auth, "SELECT count(*) FROM payments") == [(2,)]

	code, output = _main(capsys, "--apply", "--summary-saved", "--discord-id", "1")
	assert (code, output["rows"]) == (1, {})


@pytest.mark.parametrize("options, reason", [
	({}, script.REFUSALS["has_membership"]),
	({"days": 1, "in_server": True}, script.REFUSALS["in_server"]),
])
def test_request_is_refused_before_withdrawal(auth, capsys, options, reason):
	_add_person(auth, 1, **options)
	before = _dump(auth)
	code, output = _main(capsys, "--apply", "--summary-saved", "--discord-id", "1")
	assert (code, output["error"]) == (1, reason)
	assert _dump(auth) == before


def test_failure_does_not_stop_others(auth, capsys, monkeypatch):
	"""失敗した人は元のまま残り、例外の文（行の値を含みうる）は出さない"""
	_add_person(auth, 1, days=20)
	_add_person(auth, 2, days=15)
	original = purge_repository._purge_names

	def fail_for_first(cur, ids, counts):
		if ids == ["1"]:
			raise RuntimeError("見本の氏名")
		original(cur, ids, counts)

	monkeypatch.setattr(purge_repository, "_purge_names", fail_for_first)
	code, output = _main(capsys, "--apply", "--summary-saved")
	assert (code, output["purged"], output["errors"]) == (1, 1, {"RuntimeError": 1})
	assert "見本" not in json.dumps(output, ensure_ascii=False)
	assert _registration(auth, 1) == _all(1)
	assert _registration(auth, 2) == set()


def test_person_who_returned_after_listing_is_kept(auth, capsys, monkeypatch):
	"""対象を調べた後に再入会した人は、消す直前の確認で外れる"""
	_add_person(auth, 1, days=15)
	targets = script._fetch_targets()
	_query(auth, "INSERT INTO user_memberships (discord_id, membership_type) VALUES ('1', 'member')")
	sync_people.run(apply=True)
	monkeypatch.setattr(script, "_fetch_targets", lambda: targets)
	output = _main(capsys, "--apply", "--summary-saved")[1]
	assert (output["purged"], output["changed"]) == (0, 1)
	assert _registration(auth, 1) == _all(1)
