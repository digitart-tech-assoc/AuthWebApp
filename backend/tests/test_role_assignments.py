"""会員種別と admin 以外のロールの割当（role_assignments）と、新旧の割当の比較（#369）を、実際の PostgreSQL で確かめるテスト

MIGRATION_TEST_DATABASE_URL があるときだけ実行する（test_schema_from_alembic.py と同じ）。
どのテストも、終わったときに role_member_assignments との食い違いが残っていないことを、db フィクスチャ（sync_people）で確認する。
"""

import os

import pytest

from app.db import guild_repository, manifest_repository
from app.db.connection import _connect
from app.db.membership_repository import _sync_discord_managed_assignments, register_pre_member
from app.db.person_merge_repository import Presence, merge_people, preview_merge
from app.db.profile_role_repository import apply_role_plans
from app.db.role_assignment_repository import fetch_computed_assignments
from app.core.profile_roles import RolePlan
from app.scripts import compare_role_assignments, purge_withdrawn, sync_people
from tests.test_people import AUDIT, MEMBER, OBOG, PRE, SUB, _add, _remove, _save, db, head_url  # noqa: F401  （フィクスチャを含む）
from tests.test_schema_from_alembic import _query

pytestmark = pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="MIGRATION_TEST_DATABASE_URL が未設定")

ADMIN = "r-admin"
ROLES = (MEMBER, SUB, OBOG, PRE, ADMIN, "hobby", "game")


@pytest.fixture
def roles(db, monkeypatch):  # noqa: F811
	monkeypatch.setenv("ADMIN_ROLE_IDS", ADMIN)
	_query(db, "INSERT INTO role_manifests (role_id, name, position) SELECT r, r, 1 FROM unnest(ARRAY[%s]) AS r" % ",".join(f"'{r}'" for r in ROLES))
	return db


def _new(url):
	return _query(url, "SELECT role_id, discord_id FROM role_assignments ORDER BY 1, 2")


def _in_transaction(function, *args):
	with _connect() as conn:
		with conn.cursor() as cur:
			result = function(cur, *args)
		conn.commit()
	return result


def _differences():
	result = compare_role_assignments.run()
	return {role: (d["added"], d["removed"]) for role, d in result["differences"].items()}


# --- 割当を変える経路 ---

def test_saves_are_mirrored_without_type_roles(roles):
	_save({MEMBER: _add("1"), "hobby": _add("1", "2")})
	assert _new(roles) == [("hobby", "1"), ("hobby", "2")]
	_save({"hobby": {"added": ["3"], "removed": ["2"]}})
	assert _new(roles) == [("hobby", "1"), ("hobby", "3")]
	rows = [{"role_id": r, "name": r, "position": 1} for r in ROLES]
	manifest_repository.replace_manifest([], rows, {"hobby": ["4"], MEMBER: ["1", "4"]}, AUDIT)
	assert _new(roles) == [("hobby", "4")]


def test_single_user_changes_are_mirrored(roles):
	guild_repository.batch_update_user_roles("1", ["hobby", "game"], [], AUDIT)
	guild_repository.batch_update_user_roles("1", [], ["hobby"], AUDIT)
	guild_repository.add_user_to_role("2", "hobby", AUDIT)
	guild_repository.add_user_to_role("3", "hobby", AUDIT)
	guild_repository.remove_user_from_role("3", "hobby", AUDIT)
	assert _new(roles) == [("game", "1"), ("hobby", "2")]


def test_profile_and_discord_managed_roles_are_mirrored(roles):
	_in_transaction(apply_role_plans, "1", [RolePlan(managed=frozenset({"hobby", "game"}), desired=frozenset({"hobby"}))], AUDIT)
	_in_transaction(_sync_discord_managed_assignments, {"game": ["5"], ADMIN: ["5"]}, AUDIT)
	assert _new(roles) == [("game", "5"), ("hobby", "1")]


def test_role_id_change_and_deletion_follow(roles):
	_save({"hobby": _add("1"), "game": _add("1")})
	manifest_repository.update_role_id("hobby", "hobby-2", AUDIT)
	assert _new(roles) == [("game", "1"), ("hobby-2", "1")]
	manifest_repository.patch_manifest_db([], [], [], ["hobby-2"], {}, AUDIT)
	assert _new(roles) == [("game", "1")]
	# 旧テーブルにも、消したロールの割当を残さない
	assert _query(roles, "SELECT role_id, user_id FROM role_member_assignments") == [("game", "1")]


def test_merge_and_purge_follow(roles):
	_save({MEMBER: _add("1"), "hobby": _add("1")})
	register_pre_member("2", "P")
	presence = Presence(old_in_guild=False, new_in_guild=True)
	merge_people("1", "2", preview_merge("1", "2", presence)["plan_token"], "university_mail", presence, AUDIT)
	assert _new(roles) == [("hobby", "2")]
	assert _differences() == {}

	_save({MEMBER: _remove("2")})
	_query(roles, """
		UPDATE discord_accounts SET joined_at = now() - interval '9 years', left_at = now() - interval '8 years';
		UPDATE people SET withdrawn_at = now() - interval '15 days';
	""")
	assert purge_withdrawn.main(["--apply"]) == 0
	assert _new(roles) == []


def test_assignments_written_by_old_code_are_mirrored_by_script(roles):
	"""マイグレーションからデプロイまでの間に、古いコードが書いた割当。アカウントの行がない人も含む"""
	_query(roles, f"INSERT INTO role_member_assignments VALUES ('hobby', '1'), ('{MEMBER}', '1'), ('no-manifest', '1')")
	_query(roles, "INSERT INTO discord_accounts (discord_id) VALUES ('9'); INSERT INTO role_assignments VALUES ('game', '9')")
	result = sync_people.run(apply=True)
	assert (result["assignments_added"], result["assignments_removed"]) == (1, 1)
	assert _new(roles) == [("hobby", "1")]


def test_script_stops_without_type_role_ids(roles, monkeypatch, capsys):
	"""どれが会員種別のロールか分からないまま写さない"""
	_query(roles, f"INSERT INTO role_member_assignments VALUES ('{MEMBER}', '1'), ('hobby', '1')")
	monkeypatch.delenv("MEMBER_ROLE_IDS")
	assert sync_people.main(["--apply"]) == 1
	assert "MEMBER_ROLE_IDS" in capsys.readouterr().out
	assert _new(roles) == []
	monkeypatch.setenv("MEMBER_ROLE_IDS", MEMBER)
	assert sync_people.main(["--apply"]) == 0
	assert _new(roles) == [("hobby", "1")]


# --- 新旧の比較 ---

def test_type_roles_are_computed_from_memberships(roles):
	_save({MEMBER: _add("1", "2"), OBOG: _add("3"), "hobby": _add("1")})
	_save({SUB: _add("4")}, {"4": "1"})
	register_pre_member("5", "P")
	_query(roles, f"""
		INSERT INTO user_memberships (discord_id, membership_type) VALUES ('2', 'admin'), ('6', 'admin');
		INSERT INTO guild_members (user_id, username) VALUES ('2', 'x'), ('6', 'x');
		INSERT INTO role_member_assignments VALUES ('{ADMIN}', '2'), ('{ADMIN}', '6');
	""")
	sync_people.run(apply=True)
	computed = _in_transaction(fetch_computed_assignments)
	# admin の人の会員ロールも残る。種別のない admin には付かない
	assert computed == {MEMBER: {"1", "2"}, OBOG: {"3"}, SUB: {"4"}, PRE: {"5"}, ADMIN: {"2", "6"}, "hobby": {"1"}}
	assert _in_transaction(fetch_computed_assignments, "1") == {MEMBER: {"1"}, "hobby": {"1"}}
	assert _differences() == {}
	assert compare_role_assignments.main() == 0


def test_differences_are_reported(roles):
	_save({MEMBER: _add("1", "2")})
	# 会員の記録がないのにロールだけある人と、会員なのにロールがない人
	_query(roles, f"INSERT INTO role_member_assignments VALUES ('{MEMBER}', '9'); DELETE FROM role_member_assignments WHERE user_id = '2'")
	assert _differences() == {MEMBER: (["2"], ["9"])}
	assert compare_role_assignments.main() == 1
	sync_people.run(apply=True)


def test_expired_pre_member_is_expected_difference(roles):
	register_pre_member("1", "P")
	_query(roles, "UPDATE memberships SET started_at = '2020-04-01', expires_at = '2021-04-30'")
	result = compare_role_assignments.run()
	assert (result["difference_count"], result["expected_expired_pre_members"]) == (0, ["1"])
	assert _in_transaction(fetch_computed_assignments) == {}


def test_missing_role_ids_are_not_reported_as_same(roles, monkeypatch, capsys):
	monkeypatch.delenv("OBOG_ROLE_IDS")
	assert compare_role_assignments.main() == 1
	assert "OBOG_ROLE_IDS" in capsys.readouterr().out
