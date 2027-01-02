"""アカウントを変えた人の統合（#429）を、実際の PostgreSQL で確かめるテスト

MIGRATION_TEST_DATABASE_URL があるときだけ実行する（test_schema_from_alembic.py と同じ）。
どのテストも、終わったときに sync_people との食い違いが残っていないことを db フィクスチャで確認する。
1 が前のアカウント、2 が今のアカウント。
"""

import os
import threading
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import person_merge as api
from app.core.auth import get_current_principal
from app.core.exceptions import MembershipAssignmentError, PersonMergeError, SubAccountError
from app.db import person_merge_repository as repo
from app.db.membership_repository import add_to_member_list, get_pre_member_list_with_users, register_pre_member
from app.db.payment_repository import register_paid_invitation
from app.db.person_merge_repository import Presence
from app.db.sub_account_repository import create_invite, register_sub_account
from app.scripts import compare_app_roles, purge_withdrawn, sync_people
from tests.test_people import AUDIT, MEMBER, OBOG, PRE, SUB, _accounts, _add, _remove, _save, db, head_url  # noqa: F401
from tests.test_schema_from_alembic import _query

needs_db = pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="MIGRATION_TEST_DATABASE_URL が未設定")

MERGE = replace(AUDIT, operation="person_merge")
READY = Presence(old_in_guild=False, new_in_guild=True)


def _profile(url, discord_id, grade=2):
	_query(url, f"""
		INSERT INTO student_profiles (id, discord_id, student_number, name, furigana, department, phone, email_aoyama, grade)
		VALUES ('p{discord_id}', '{discord_id}', '1582300{discord_id}', '見本 {discord_id}', '', '学科', '000', 'm{discord_id}@example.com', {grade})
	""")
	sync_people.run(apply=True)


def _join(url, discord_id):
	"""今のアカウントで、サーバーに参加して申請した人"""
	register_pre_member(discord_id, "P")
	_query(url, f"""
		INSERT INTO join_requests (id, email, name, form_type, status, discord_id, discord_linked_at)
		VALUES ('j{discord_id}', 'n{discord_id}@example.com', '見本 申請', 'aoyama-student', 'verified', '{discord_id}', now())
	""")
	sync_people.run(apply=True)


def _preview(presence=READY, old="1", new="2"):
	return repo.preview_merge(old, new, presence)


def _merge(presence=READY, old="1", new="2", **kwargs):
	return repo.merge_people(old, new, _preview(presence, old, new)["plan_token"], "university_mail", presence, MERGE, **kwargs)


def _blockers(presence=READY, old="1", new="2"):
	return [b["code"] for b in _preview(presence, old, new)["blockers"]]


def _types(url):
	return _query(url, "SELECT discord_id, membership_type FROM user_memberships ORDER BY 1, 2")


def _roles(url, discord_id):
	return [row[0] for row in _query(url, f"SELECT role_id FROM role_member_assignments WHERE user_id = '{discord_id}' ORDER BY 1")]


def _dump(url):
	tables = _query(url, "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")
	return {t: _query(url, f"SELECT t::text FROM {t} t ORDER BY 1") for (t,) in tables}


@pytest.fixture
def moved(db):  # noqa: F811
	"""会員の 1 が、2 に変えた状態（2 は参加と申請だけ）"""
	_save({MEMBER: _add("1"), "r-hobby": _add("1")})
	register_paid_invitation("1", "現金", "999", AUDIT)
	_profile(db, "1")
	_query(db, """
		INSERT INTO member_survey_responses (profile_id, student_number, survey_version, answers, person_id)
			SELECT 'p1', '', '2026-v1', '{}', person_id FROM discord_accounts WHERE discord_id = '1';
		INSERT INTO year_end_responses (fiscal_year, discord_id) VALUES (2025, '1');
	""")
	_join(db, "2")
	return db


@needs_db
def test_member_moves_to_new_account(moved):
	kept_person = _query(moved, "SELECT person_id::text FROM discord_accounts WHERE discord_id = '1'")[0][0]
	preview = _preview()
	assert preview["blockers"] == []
	assert (preview["old"]["name"], preview["new"]["name"]) == ("見本 1", "見本 申請")
	assert (preview["membership_type"], preview["voided_payment"]) == ("member", None)
	assert preview["records"] == {
		"profile": 1, "payments": 1, "sub_accounts": 0, "join_requests": 1, "survey_responses": 1, "year_end_responses": 1,
	}

	assert _merge() == {"membership_type": "member", "payment_voided": False}

	assert _types(moved) == [("2", "member")]
	assert (_roles(moved, "1"), _roles(moved, "2")) == ([], ["r-hobby", MEMBER])
	assert _query(moved, "SELECT discord_id, account_type, person_id::text FROM discord_accounts ORDER BY 1") == [
		("1", "former", kept_person), ("2", "main", kept_person),
	]
	assert _query(moved, "SELECT id::text FROM people") == [(kept_person,)]
	assert _query(moved, "SELECT discord_id, person_id::text FROM student_profiles") == [("2", kept_person)]
	assert _query(moved, "SELECT discord_id FROM year_end_responses") == [("2",)]
	for table in ("payments", "join_requests", "member_survey_responses"):
		assert _query(moved, f"SELECT person_id::text FROM {table}") == [(kept_person,)]
	assert _query(moved, "SELECT status, end_reason FROM memberships ORDER BY status") == [("member", None), ("pre_member", "merge")]
	member, = get_pre_member_list_with_users(include_joined=True)
	assert (member["discord_id"], member["name"], member["is_paid"]) == ("2", "見本 1", True)
	assert compare_app_roles.run()["differences"] == {}


@needs_db
def test_merge_is_audited_without_personal_information(moved):
	_merge()
	logs = _query(moved, """
		SELECT target_type, target_id, before, after FROM role_audit_logs WHERE operation = 'person_merge' ORDER BY target_type, target_id
	""")
	assert [(t, i) for t, i, *_ in logs if t != "person"] == [
		("member_roles", "1"), ("member_roles", "2"), ("membership", "1"), ("membership", "2"),
	]
	(_, person_id, before, after), = [log for log in logs if log[0] == "person"]
	assert [(person_id,)] == _query(moved, "SELECT id::text FROM people")
	assert (before["discord_id"], after["discord_id"], after["verified_by"]) == ("1", "2", "university_mail")
	assert before["merged_person_id"] not in (None, person_id)
	assert "見本" not in str(logs) and "@" not in str(logs)


@needs_db
@pytest.mark.parametrize("first, second", [("1", "2"), ("2", "1")])
def test_later_payment_is_voided(moved, first, second):
	"""両方に支払いがあれば、先に記録したほうを残す"""
	register_paid_invitation("2", "振込", "999", AUDIT)
	_query(moved, "UPDATE payments SET recorded_at = CASE note WHEN '現金' THEN '2026-04-0%s'::timestamptz ELSE '2026-04-0%s' END" % (first, second))
	kept, voided = ("現金", "振込") if first == "1" else ("振込", "現金")
	preview = _preview()
	assert (preview["kept_payment"]["note"], preview["voided_payment"]["note"]) == (kept, voided)
	assert _merge()["payment_voided"] is True
	assert _query(moved, "SELECT note, voided_at IS NOT NULL, voided_by FROM payments ORDER BY voided_at NULLS FIRST") == [
		(kept, False, None), (voided, True, "999"),
	]
	# 旧テーブルでの取り消しと見分けられる（sync_people で取り込み直さない）
	assert _query(moved, """
		SELECT count(*) FROM role_audit_logs WHERE target_type = 'paid_invitation' AND action = 'delete' AND before ? 'payment_id'
	""") == [(1,)]


@needs_db
def test_returning_person_keeps_payment(db):  # noqa: F811
	"""退会した人が別のアカウントで戻ったとき、支払い済みの仮会員になり、退会の記録が消える"""
	_save({MEMBER: _add("1")})
	register_paid_invitation("1", None, "999", AUDIT)
	_save({MEMBER: _remove("1")})
	_join(db, "2")
	started = _query(db, "SELECT started_at FROM memberships WHERE ended_at IS NULL")
	assert _merge()["membership_type"] == "pre_member"
	assert (_types(db), _roles(db, "2")) == ([("2", "pre_member")], [PRE])
	assert _query(db, "SELECT withdrawn_at FROM people") == [(None,)]
	# 今のアカウントの仮会員の履歴を、そのまま引き継ぐ
	assert _query(db, "SELECT started_at FROM memberships WHERE ended_at IS NULL") == started
	assert get_pre_member_list_with_users()[0]["is_paid"] is True


@needs_db
def test_member_wins_over_old_pre_member(db):  # noqa: F811
	register_pre_member("1", "P")
	_save({MEMBER: _add("2")})
	_profile(db, "2")
	assert _merge()["membership_type"] == "member"
	assert (_types(db), _roles(db, "2")) == ([("2", "member")], [MEMBER])
	assert _query(db, "SELECT discord_id FROM student_profiles") == [("2",)]


@needs_db
def test_new_account_without_person(moved):
	"""今のアカウントに、まだ記録がない（参加の通知を受け取れなかった）人"""
	assert _merge(new="3")["membership_type"] == "member"
	assert ("3", "member") in _types(moved)


@needs_db
def test_new_account_with_only_roles(moved):
	"""discord_accounts に行がなく、ロールの割当だけがある人も、確認した内容のまま統合できる"""
	_query(moved, "INSERT INTO role_member_assignments VALUES ('r-early', '3')")
	assert _blockers(new="3") == []
	assert _merge(new="3")["membership_type"] == "member"
	assert _roles(moved, "3") == ["r-early", "r-hobby", MEMBER]


@needs_db
def test_sub_account_follows_new_account(moved):
	create_invite("1", "hash")
	register_sub_account("hash", "5", AUDIT)
	_query(moved, "UPDATE sub_account_invites SET used_at = now()")
	_merge()
	assert _query(moved, "SELECT discord_id, owner_discord_id FROM user_memberships WHERE membership_type = 'sub_user'") == [("5", "2")]
	assert _accounts(moved)["5"][:2] == ("sub", "1+2+5")
	assert compare_app_roles.run()["differences"] == {}


@needs_db
def test_admin_and_unmanageable_roles_are_not_moved(moved, monkeypatch):
	monkeypatch.setenv("ADMIN_ROLE_IDS", "r-admin")
	_query(moved, "INSERT INTO role_member_assignments VALUES ('r-admin', '1'), ('r-top', '1')")
	_merge(unmanageable_role_ids=frozenset({"r-top"}))
	assert (_roles(moved, "1"), _roles(moved, "2")) == (["r-admin", "r-top"], ["r-hobby", MEMBER])


def _sub(url):
	_save({SUB: _add("2")}, {"2": "9"})


def _overlapping_survey(url):
	_query(url, """
		INSERT INTO member_survey_responses (student_number, survey_version, answers, person_id)
		SELECT '', '2026-v1', '{}', person_id FROM discord_accounts WHERE discord_id = '2'
	""")


@needs_db
@pytest.mark.parametrize("setup, presence, code", [
	pytest.param(None, Presence(True, True), "old_in_server", id="old in server"),
	pytest.param(None, Presence(False, False), "new_not_in_server", id="new not in server"),
	pytest.param(lambda url: _profile(url, "2"), READY, "both_have_profile", id="profiles"),
	pytest.param(_overlapping_survey, READY, "survey_overlap", id="survey"),
	pytest.param(
		lambda url: _query(url, "INSERT INTO year_end_responses (fiscal_year, discord_id) VALUES (2025, '2')"),
		READY, "year_end_overlap", id="year end",
	),
	pytest.param(lambda url: _save({PRE: _remove("2"), OBOG: _add("2")}), READY, "membership_conflict", id="member and obog"),
])
def test_blocked_merge_changes_nothing(moved, setup, presence, code):
	if setup is not None:
		setup(moved)
	assert _blockers(presence) == [code]
	before = _dump(moved)
	with pytest.raises(PersonMergeError) as error:
		_merge(presence)
	assert error.value.code == code
	assert _dump(moved) == before


@needs_db
def test_sub_accounts_and_unknown_accounts_are_blocked(moved):
	create_invite("1", "hash")
	register_sub_account("hash", "5", AUDIT)
	assert _blockers(new="5") == ["sub_account"]
	assert _blockers(old="5") == ["sub_account"]
	assert _blockers(old="404") == ["old_not_found"]


@needs_db
def test_sub_account_limit(moved):
	_save({PRE: _remove("2"), MEMBER: _add("2")})
	for owner, sub in (("1", "5"), ("2", "6")):
		create_invite(owner, f"hash{owner}")
		register_sub_account(f"hash{owner}", sub, AUDIT)
	assert _blockers() == ["sub_account_limit"]


@needs_db
def test_changed_plan_is_rejected(moved):
	token = _preview()["plan_token"]
	assert _preview()["plan_token"] == token
	register_paid_invitation("2", None, "999", AUDIT)
	before = _dump(moved)
	with pytest.raises(PersonMergeError) as error:
		repo.merge_people("1", "2", token, "university_mail", READY, MERGE)
	assert error.value.code == "plan_changed"
	assert _dump(moved) == before


@needs_db
def test_former_account_gets_no_privilege(moved):
	_merge()
	assert _blockers() == ["already_merged"]
	# サーバーに戻ってきても、仮会員にしない
	assert register_pre_member("1", "P")["membership_type"] == "former"
	_query(moved, "INSERT INTO guild_members (user_id, username) VALUES ('1', 'old'), ('2', 'new')")
	sync_people.run(apply=True)
	assert _accounts(moved)["1"] == ("former", "1+2", "in")
	with pytest.raises(MembershipAssignmentError) as error:
		_save({MEMBER: _add("1")})
	assert error.value.reason == "former_account"
	with pytest.raises(ValueError):
		add_to_member_list("1", "999", None, AUDIT)
	create_invite("2", "hash")
	with pytest.raises(SubAccountError):
		register_sub_account("hash", "1", AUDIT)
	assert (_types(moved), _roles(moved, "1")) == ([("2", "member")], [])
	assert compare_app_roles.run()["differences"] == {}


@needs_db
def test_old_account_is_marked_as_left_before_next_sync(moved):
	"""抜けた後に「Discord から同期」をしていなくても、退出済みにする"""
	_query(moved, "INSERT INTO guild_members (user_id, username) VALUES ('1', 'old'), ('2', 'new')")
	sync_people.run(apply=True)
	assert _accounts(moved)["1"][2] == "in"
	_merge()
	assert {i: (a[0], a[2]) for i, a in _accounts(moved).items()} == {"1": ("former", "left"), "2": ("main", "in")}


@needs_db
def test_unpaid_former_account_cannot_be_sub_account(db):  # noqa: F811
	register_pre_member("1", "P")
	_save({MEMBER: _add("2", "3")})
	_merge()
	create_invite("3", "hash")
	with pytest.raises(SubAccountError) as error:
		register_sub_account("hash", "1", AUDIT)
	assert error.value.code == "has_member_records"
	with pytest.raises(MembershipAssignmentError):
		_save({SUB: _add("1")}, {"1": "3"})


@needs_db
def test_switch_back_to_former_account(moved):
	"""前のアカウントをもう一度使うときは、逆向きに統合する"""
	_merge()
	register_pre_member("1", "P")
	assert _blockers(old="2", new="1") == []
	_merge(old="2", new="1")
	assert _types(moved) == [("1", "member")]
	assert [(i, a[0]) for i, a in _accounts(moved).items()] == [("1", "main"), ("2", "former")]
	assert compare_app_roles.run()["differences"] == {}


@needs_db
def test_all_accounts_are_purged_after_withdrawal(moved):
	_merge()
	_save({MEMBER: _remove("2")})
	_query(moved, """
		DELETE FROM guild_members;
		UPDATE discord_accounts SET joined_at = now() - interval '9 years', left_at = now() - interval '8 years';
		UPDATE people SET withdrawn_at = now() - interval '15 days';
		UPDATE join_requests SET updated_at = now() - interval '1 year';
	""")
	assert purge_withdrawn.main(["--apply", "--summary-saved"]) == 0
	for table in ("student_profiles", "join_requests", "member_survey_responses", "year_end_responses", "memberships"):
		assert _query(moved, f"SELECT count(*) FROM {table}") == [(0,)]


@needs_db
def test_concurrent_merges_run_once(moved):
	token = _preview()["plan_token"]
	results = []

	def run():
		try:
			results.append(repo.merge_people("1", "2", token, "university_mail", READY, MERGE)["membership_type"])
		except PersonMergeError as e:
			results.append(e.code)

	threads = [threading.Thread(target=run) for _ in range(2)]
	for thread in threads:
		thread.start()
	for thread in threads:
		thread.join()
	assert sorted(results) == ["already_merged", "member"]


# --- 検索 ---

@needs_db
@pytest.mark.parametrize("query, found", [
	("15823001", ["1"]), ("1582300", ["1"]), ("１５８２３００１", ["1"]), ("見本1", ["1"]), ("見本　1", ["1"]),
	("申請", ["2"]), ("old_user", ["1"]), ("新しい名前", ["2"]), ("%", []), ("_", ["1"]), ("存在しない", []),
])
def test_search(moved, query, found):
	"""抜けた人も、学生番号・氏名・Discord 名・Discord ID で見つかる。記号は文字として扱う"""
	_query(moved, """
		UPDATE discord_accounts SET username = 'old_user', joined_at = now() - interval '1 day', left_at = now() WHERE discord_id = '1';
		UPDATE discord_accounts SET username = 'newuser', display_name = '新しい 名前', joined_at = now(), left_at = NULL WHERE discord_id = '2';
	""")
	result = repo.search_accounts(query)
	assert [a["discord_id"] for a in result["accounts"]] == found
	assert result["truncated"] is False
	for account in result["accounts"]:
		old = account["discord_id"] == "1"
		assert (account["in_server"], account["membership_types"]) == (not old, ["member" if old else "pre_member"])


@needs_db
def test_search_is_limited(db):  # noqa: F811
	_query(db, "INSERT INTO discord_accounts (discord_id, username) SELECT i::text, 'same' FROM generate_series(100, 110) AS i")
	result = repo.search_accounts("same")
	assert (len(result["accounts"]), result["truncated"]) == (repo.SEARCH_LIMIT, True)
	# Discord ID は、全体が一致したときだけ見つかる
	assert [a["discord_id"] for a in repo.search_accounts(" 105 ")["accounts"]] == ["105"]
	assert repo.search_accounts("10")["accounts"] == []


# --- API ---

URL = "/api/v1/members/merge"
BODY = {"old_discord_id": "100", "new_discord_id": " 200 "}
EXECUTE = {**BODY, "plan_token": "t", "verified_by": "student_id_card"}


@pytest.fixture
def client(monkeypatch):
	monkeypatch.setenv("DISCORD_TOKEN", "token")
	monkeypatch.setenv("DISCORD_GUILD_ID", "1")
	monkeypatch.setattr(api, "fetch_unmanageable_role_ids", AsyncMock(return_value=frozenset({"104"})))
	monkeypatch.setattr(api, "fetch_guild_member", AsyncMock(side_effect=lambda g, i, t: {"user_id": i} if i == "200" else None))

	def login(role="admin"):
		main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "discord_id": "900", "app_role": role}
		return TestClient(main.app)

	yield login
	main.app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["none", "pre_member", "member", "sub_user", "obog"])
def test_only_admin(client, role):
	assert client(role).post(f"{URL}/preview", json=BODY).status_code == 403
	assert client(role).post(URL, json=EXECUTE).status_code == 403
	assert client(role).post(f"{URL}/search", json={"query": "見本"}).status_code == 403


def test_api_checks_discord_and_passes_values(client, monkeypatch):
	calls = []
	monkeypatch.setattr(repo, "preview_merge", lambda *args: calls.append(args) or {"plan_token": "t"})
	monkeypatch.setattr(repo, "merge_people", lambda *args: calls.append(args) or {"membership_type": "member"})
	assert client().post(f"{URL}/preview", json=BODY).json() == {"ok": True, "plan_token": "t"}
	assert client().post(URL, json=EXECUTE).json() == {"ok": True, "membership_type": "member"}
	assert calls[0] == ("100", "200", READY)
	*values, audit, unmanageable = calls[1]
	assert values == ["100", "200", "t", "student_id_card", READY]
	assert (audit.operation, audit.actor_discord_id, unmanageable) == ("person_merge", "900", {"104"})


@pytest.mark.parametrize("body", [
	{**EXECUTE, "old_discord_id": "abc"}, {**EXECUTE, "verified_by": "phone"}, {k: v for k, v in EXECUTE.items() if k != "verified_by"},
])
def test_invalid_request_is_rejected(client, body):
	assert client().post(URL, json=body).status_code == 422


def test_search_query_is_not_logged(client, monkeypatch, caplog):
	assert client().post(f"{URL}/search", json={"query": " 見 "}).status_code == 422

	def fail(query):
		raise RuntimeError(query)

	monkeypatch.setattr(repo, "search_accounts", fail)
	with caplog.at_level("DEBUG"):
		response = client().post(f"{URL}/search", json={"query": "見本 太郎"})
	assert response.status_code == 500
	assert "見本" not in response.text + caplog.text


def test_errors_tell_only_the_code(client, monkeypatch, caplog):
	def fail(*args):
		raise PersonMergeError("plan_changed")

	monkeypatch.setattr(repo, "merge_people", fail)
	response = client().post(URL, json=EXECUTE)
	assert (response.status_code, response.json()["detail"]["code"]) == (409, "plan_changed")
	same = client().post(f"{URL}/preview", json={**BODY, "old_discord_id": "200"})
	assert (same.status_code, same.json()["detail"]["code"]) == (409, "same_account")
	monkeypatch.setattr(api, "fetch_guild_member", AsyncMock(side_effect=RuntimeError("secret")))
	response = client().post(f"{URL}/preview", json=BODY)
	assert response.status_code == 502
	assert "secret" not in response.text + caplog.text
