"""読み取りの切り替え（MEMBERSHIP_SOURCE。#369）を、実際の PostgreSQL で確かめるテスト

MIGRATION_TEST_DATABASE_URL があるときだけ実行する（test_schema_from_alembic.py と同じ）。
実 DB を使うほかのテストも、CI で MEMBERSHIP_SOURCE=memberships にして、もう一度すべて実行する。
"""

import os
from datetime import date

import pytest

from app.db import guild_repository, membership_repository, user_repository, year_end_repository
from app.db.connection import _connect
from app.db.membership_source import validate_membership_source
from app.db.payment_repository import register_paid_invitation
from app.scripts import compare_app_roles, compare_role_assignments, sync_people
from tests.test_people import AUDIT, MEMBER, OBOG, PRE, SUB, _add, _save, db, head_url  # noqa: F401  （フィクスチャを含む）
from tests.test_schema_from_alembic import _query

needs_db = pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="MIGRATION_TEST_DATABASE_URL が未設定")

ADMIN = "r-admin"
SOURCES = ("legacy", "memberships")
TYPES = ("member", "admin", "pre_member", "obog", "sub_user")
# 1: 会員 / 2: 会員で admin / 3: OB/OG / 4: 1 のサブアカウント / 5: 仮会員 / 6: admin だけ / 7: 種別なし
IDS = [str(i) for i in range(1, 8)]
ROLES = {"1": "member", "2": "admin", "3": "obog", "4": "sub_user", "5": "pre_member", "6": "admin", "7": "none"}


@pytest.fixture
def people(db, monkeypatch):  # noqa: F811
	monkeypatch.setenv("ADMIN_ROLE_IDS", ADMIN)
	_query(db, "INSERT INTO role_manifests (role_id, name, position) SELECT r, r, 1 FROM unnest(ARRAY['%s']) AS r" % "','".join((MEMBER, SUB, OBOG, PRE, ADMIN, "hobby")))
	_save({MEMBER: _add("1", "2"), OBOG: _add("3"), "hobby": _add("1", "4", "7")})
	_save({SUB: _add("4")}, {"4": "1"})
	membership_repository.register_pre_member("5", "P")
	register_paid_invitation("5", None, "999", AUDIT)
	_query(db, f"""
		INSERT INTO guild_members (user_id, username) SELECT i::text, 'user-' || i FROM generate_series(1, 7) AS i;
		INSERT INTO user_memberships (discord_id, membership_type) VALUES ('2', 'admin'), ('6', 'admin');
		INSERT INTO role_member_assignments VALUES ('{ADMIN}', '2'), ('{ADMIN}', '6');
		INSERT INTO users (user_id, discord_id) SELECT 'u' || i, i::text FROM generate_series(1, 7) AS i;
		INSERT INTO student_profiles (id, discord_id, student_number, name, furigana, department, phone, grade)
			SELECT 'p' || i, i::text, '1582300' || i, '見本', '', '', '', 2 FROM generate_series(1, 2) AS i;
		INSERT INTO year_end_rounds (fiscal_year, closes_on) VALUES (2026, '2027-03-20');
		INSERT INTO year_end_responses (fiscal_year, discord_id, answer, after_leaving, answered_at) VALUES (2026, '1', 'leave', 'obog', now());
	""")
	sync_people.run(apply=True)
	return db


def _read_all():
	"""切り替える読み取りの結果。付けた人・日時は、新しいテーブルにない種別があるため除く"""
	lists = membership_repository.get_member_lists()
	overview = year_end_repository.get_overview(2026)
	return {
		"app_role": {i: user_repository._resolve_role_from_memberships(i) for i in IDS},
		"user_role": {i: user_repository.get_user_role(f"u{i}") for i in IDS},
		"type": {i: membership_repository.get_user_membership_type(i) for i in IDS},
		"lists": {name: sorted(row["discord_id"] for row in rows) for name, rows in lists.items()},
		"is": {i: [f(i) for f in (
			membership_repository.is_member, membership_repository.is_admin, membership_repository.is_pre_member, membership_repository.is_obog,
		)] for i in IDS},
		"counts": {t: membership_repository.get_membership_count(t) for t in TYPES},
		"pre_members": membership_repository.get_pre_member_list_v2(),
		"member_page": [
			(m["discord_id"], m["join_status"], m["is_paid"], m["assigned_at"], m["joined_at"])
			for m in membership_repository.get_pre_member_list_with_users(include_joined=True)
		],
		"assignments": {role: sorted(users) for role, users in guild_repository.fetch_role_assignments().items()},
		"own_assignments": {i: sorted(guild_repository.fetch_role_assignments_for_user(i)) for i in IDS},
		"year_end": [(m["discord_id"], m["membership_types"]) for m in overview["members"]],
		"untargeted": [m["discord_id"] for m in overview["untargeted"]],
		"pending_leaves": year_end_repository.count_pending_leaves(),
		"own_year_end": {i: year_end_repository.get_own_answer(2026, 2026, i)["is_member"] for i in IDS},
		# 「Discord から同期」の応答（同じトランザクションの中で読む）
		"sync_diff": {t: _in_transaction(membership_repository._membership_diff, t, {"1"}) for t in TYPES},
		"sync_lists": {t: sorted(r["discord_id"] for r in _in_transaction(membership_repository._fetch_membership_rows, t)) for t in TYPES},
	}


def _in_transaction(function, *args):
	with _connect() as conn:
		with conn.cursor() as cur:
			return function(cur, *args)


def _by_source(monkeypatch):
	result = []
	for source in SOURCES:
		monkeypatch.setenv("MEMBERSHIP_SOURCE", source)
		result.append(_read_all())
	return result


@needs_db
def test_both_sources_return_same_values(people, monkeypatch):
	legacy, memberships = _by_source(monkeypatch)
	assert legacy == memberships
	assert memberships["app_role"] == ROLES
	assert memberships["assignments"] == {
		MEMBER: ["1", "2"], OBOG: ["3"], SUB: ["4"], PRE: ["5"], ADMIN: ["2", "6"], "hobby": ["1", "4", "7"],
	}
	assert memberships["pending_leaves"] == [{"fiscal_year": 2026, "count": 1}]
	assert compare_app_roles.run()["difference_count"] == compare_role_assignments.run()["difference_count"] == 0


@needs_db
def test_old_tables_are_not_read_after_switch(people, monkeypatch):
	"""切り替えた読み取りは、今のテーブルがなくても同じ結果を返す（読み残しがないことの確認。#370 で今のテーブルを消す）"""
	monkeypatch.setenv("MEMBERSHIP_SOURCE", "memberships")
	expected = _read_all()
	old_tables = ("user_memberships", "role_member_assignments")
	_query(people, "; ".join(f"ALTER TABLE {t} RENAME TO hidden_{t}" for t in old_tables))
	try:
		assert _read_all() == expected
		assert year_end_repository.start_round(2024, date(2999, 1, 1), "999") == 2
		_query(people, "UPDATE year_end_responses SET kind = 'graduating' WHERE fiscal_year = 2024")
		year_end_repository.save_button_answer(2024, "1", "graduate")
	finally:
		_query(people, "; ".join(f"ALTER TABLE hidden_{t} RENAME TO {t}" for t in old_tables))


@needs_db
def test_intended_differences(people, monkeypatch):
	"""切り替えると、期限切れの仮会員と、抜けた admin は、すぐに権限を失う"""
	_query(people, """
		UPDATE memberships SET started_at = '2020-04-01', expires_at = '2021-04-30' WHERE status = 'pre_member';
		UPDATE discord_accounts SET left_at = now() WHERE discord_id = '6'; DELETE FROM guild_members WHERE user_id = '6';
	""")
	legacy, memberships = _by_source(monkeypatch)
	assert legacy["app_role"] == ROLES
	assert memberships["app_role"] == {**ROLES, "5": "none", "6": "none"}
	assert memberships["is"]["5"] == [False] * 4
	assert (memberships["lists"]["pre_member_list"], memberships["lists"]["admin_list"]) == ([], ["2"])
	assert PRE not in memberships["assignments"] and memberships["assignments"][ADMIN] == ["2"]


@needs_db
@pytest.mark.parametrize("source", SOURCES)
def test_changes_are_visible_immediately_in_both_sources(people, monkeypatch, source):
	"""どちらの設定でも、変更は両方のテーブルに書くため、切り替えても切り戻しても同じ内容が見える"""
	monkeypatch.setenv("MEMBERSHIP_SOURCE", source)
	_save({MEMBER: {"added": [], "removed": ["1"]}, OBOG: _add("1")})
	membership_repository.register_pre_member("7", "P")
	guild_repository.batch_update_user_roles("5", ["hobby"], [], AUDIT)
	year_end_repository.start_round(2025, date(2026, 3, 20), "999")
	legacy, memberships = _by_source(monkeypatch)
	assert legacy == memberships
	assert (memberships["app_role"]["1"], memberships["app_role"]["4"], memberships["app_role"]["7"]) == ("obog", "sub_user", "pre_member")
	assert memberships["assignments"]["hobby"] == ["1", "4", "5", "7"]


@pytest.mark.parametrize("value, valid", [(None, True), ("", True), ("legacy", True), ("memberships", True), ("membership", False)])
def test_unknown_source_stops_startup(monkeypatch, value, valid):
	monkeypatch.delenv("MEMBERSHIP_SOURCE", raising=False)
	if value is not None:
		monkeypatch.setenv("MEMBERSHIP_SOURCE", value)
	if valid:
		validate_membership_source()
	else:
		with pytest.raises(RuntimeError):
			validate_membership_source()
