"""自分のアカウントで本入会を試し、元に戻す機能（/api/v1/dev/trial、#471）を、実際の PostgreSQL で確かめるテスト

MIGRATION_TEST_DATABASE_URL があるときだけ実行する（test_schema_from_alembic.py と同じ）。Discord とメールは偽物を使う。
"""

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.api.v1 import student
from app.core import dev_role_override
from app.core.rate_limit import SlidingWindowRateLimiter
from app.db import dev_trial_repository
from app.db.membership_repository import register_pre_member, set_admin_membership
from app.db.payment_repository import register_paid_invitation
from app.scripts import sync_people
from app.services import dev_trial, profile_role_sync
from tests.test_dev_api import _app, _dump, _role, _switch
from tests.test_people import AUDIT, MEMBER, OBOG, PRE, SUB, _add, _save, db, head_url  # noqa: F401  （フィクスチャを含む）
from tests.test_schema_from_alembic import _query

pytestmark = pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="MIGRATION_TEST_DATABASE_URL が未設定")

ADMIN, LAW, B1, TOPIC, BOT_ONLY = "r-admin", "r-law", "r-b1", "r-topic", "r-bot"
PROFILE = {
	"student_number": "15826001", "name": "見本", "furigana": "ミホン", "department": "法学部 法学科",
	"phone": "00000000000", "grade": 1,
}
SEED = """
INSERT INTO role_categories (id, name) VALUES ('c-dep', '学部学科'), ('c-grade', '学年');
INSERT INTO role_manifests (role_id, name, position, category_id) VALUES
	('r-member', 'member', 1, NULL), ('r-pre', 'pre', 2, NULL), ('r-obog', 'obog', 3, NULL), ('r-sub', 'sub', 4, NULL),
	('r-admin', 'admin', 5, NULL), ('r-law', '法学部', 6, 'c-dep'), ('r-b1', 'B1', 7, 'c-grade'),
	('r-topic', 'topic', 8, NULL), ('r-bot', 'bot', 9, NULL);
INSERT INTO guild_members (user_id, username) SELECT i, 'user-' || i FROM unnest(ARRAY['1', '2', '3']) AS i;
"""
# 大学メールの認証済みの申請・プロフィール・アンケート・認証コード・年度末の回答
RECORDS = """
INSERT INTO join_requests (id, email, name, form_type, status, discord_id, person_id)
	SELECT 'j1', 'a5826001@aoyama.ac.jp', '見本', 'aoyama-student', 'verified', '1', person_id FROM discord_accounts WHERE discord_id = '1';
INSERT INTO student_profiles (id, discord_id, student_number, name, furigana, department, phone, email_aoyama, grade, email_verified, person_id)
	SELECT 'p1', '1', '15826001', '見本', 'ミホン', '法学部 法学科', '00000000000', 'a5826001@aoyama.ac.jp', 1, true, person_id
	FROM discord_accounts WHERE discord_id = '1';
INSERT INTO member_survey_responses (profile_id, student_number, survey_version, answers, person_id)
	SELECT 'p1', '15826001', 'v1', '{}', person_id FROM discord_accounts WHERE discord_id = '1';
INSERT INTO email_verifications (person_id, email, code_hash, expires_at, verified_at)
	SELECT person_id, 'a5826001@aoyama.ac.jp', 'x', now(), now() FROM discord_accounts WHERE discord_id = '1';
"""


@pytest.fixture
def env(db, monkeypatch):  # noqa: F811
	"""Discord のロールを roles に持つアプリ。api・メールの認証コード・Discord への変更を偽物にする"""
	for name, value in {
		"FASTAPI_ENV": "development", "ADMIN_ROLE_IDS": ADMIN, "DISCORD_TOKEN": "t", "DISCORD_GUILD_ID": "g",
	}.items():
		monkeypatch.setenv(name, value)
	monkeypatch.setattr(dev_role_override, "_overrides", {})
	discord = SimpleNamespace(roles={"1": {TOPIC, BOT_ONLY}}, unmanageable=frozenset({BOT_ONLY}), fail=False, code=None)

	async def member(guild_id, user_id, token, **kwargs):
		return {"role_ids": sorted(discord.roles[user_id])} if user_id in discord.roles else None

	async def set_roles(guild_id, user_id, role_ids, token):
		if discord.fail:
			raise RuntimeError("discord down")
		discord.roles[user_id] = set(role_ids)

	async def add(guild_id, user_id, role_id, token, **kwargs):
		discord.roles[user_id].add(role_id)

	async def remove(guild_id, user_id, role_id, token, **kwargs):
		discord.roles[user_id].discard(role_id)

	class Mail:
		async def send_otp_email(self, *, code, **kwargs):
			discord.code = code
			return {"status": "success"}

	monkeypatch.setattr(dev_trial, "fetch_guild_member", member)
	monkeypatch.setattr(dev_trial, "fetch_bot_role_control", AsyncMock(side_effect=lambda: SimpleNamespace(unmanageable=discord.unmanageable)))
	monkeypatch.setattr(dev_trial, "fetch_guild_roles", AsyncMock(side_effect=lambda *a: [
		{"role_id": row[0]} for row in _query(db, "SELECT role_id FROM role_manifests")
	]))
	monkeypatch.setattr(dev_trial, "set_member_roles", set_roles)
	monkeypatch.setattr(profile_role_sync, "fetch_guild_member", member)
	monkeypatch.setattr(profile_role_sync, "add_role_to_member", add)
	monkeypatch.setattr(profile_role_sync, "remove_role_from_member", remove)
	monkeypatch.setattr(student, "add_role_to_member", add)
	monkeypatch.setattr(student, "fetch_unmanageable_role_ids", AsyncMock(side_effect=lambda: discord.unmanageable))
	monkeypatch.setattr(student, "BrevoClient", Mail)
	for limiter in ("_otp_send_limiter", "_otp_verify_limiter"):
		monkeypatch.setattr(student, limiter, SlidingWindowRateLimiter(100, 60))
	_query(db, SEED)
	return SimpleNamespace(url=db, call=_app(monkeypatch), discord=discord)


def _state(env):
	"""DB の全テーブル（監査ログを除く）と、Discord のロール"""
	tables = _dump(env.url)
	tables.pop("role_audit_logs")
	return tables, {user: set(roles) for user, roles in env.discord.roles.items()}


def _setup(env, kind):
	if kind in ("member", "owner"):  # owner は、サブアカウント（2）を持つ会員
		subs = {SUB: _add("2")} if kind == "owner" else {}
		_save({MEMBER: _add("1"), **subs, LAW: _add("1"), B1: _add("1"), TOPIC: _add("1")}, {"2": "1"} if subs else None)
		register_paid_invitation("1", None, "999", AUDIT)
		_query(env.url, RECORDS)
		env.discord.roles["1"] |= {MEMBER, LAW, B1}
	elif kind == "admin":
		_save({MEMBER: _add("1")})
		set_admin_membership("1", True)
		env.discord.roles["1"] |= {MEMBER, ADMIN}
	elif kind == "obog":
		_save({OBOG: _add("1")})
		env.discord.roles["1"] |= {OBOG}
	elif kind.startswith("pre_member"):
		register_pre_member("1", "P")
		env.discord.roles["1"] |= {PRE}
		if kind.endswith("+paid"):
			register_paid_invitation("1", None, "999", AUDIT)
	# ほかの人（支払い済みの会員）。最後まで変わらないことを確かめる
	_save({MEMBER: _add("3")})
	register_paid_invitation("3", None, "999", AUDIT)
	sync_people.run(apply=True)
	assert _role(env.call) == ("member" if kind == "owner" else kind.removesuffix("+paid"))


def _start(env, is_paid=True, status=200):
	res = env.call("POST", "/api/v1/dev/trial", json={"is_paid": is_paid})
	assert res.status_code == status, res.text
	return res.json()


def _finish(env, status=200):
	res = env.call("DELETE", "/api/v1/dev/trial")
	assert res.status_code == status, res.text
	return res.json()


def _register(env):
	"""認証コードの送信から登録まで、画面と同じ順に API を呼ぶ"""
	assert env.call("POST", "/api/v1/student/validate-eligibility").json()["can_register"] is True
	res = env.call("POST", "/api/v1/student/otp/send", json={"student_number": PROFILE["student_number"], "name": "見本"})
	assert res.status_code == 200, res.text
	assert env.call("POST", "/api/v1/student/otp/verify", json={"code": env.discord.code}).status_code == 200
	res = env.call("POST", "/api/v1/student/profile", json=PROFILE)
	assert res.status_code == 200, res.text


@pytest.mark.parametrize("kind", ["none", "pre_member", "pre_member+paid", "member", "obog", "admin"])
def test_registration_can_be_tried_and_restored(env, kind):
	"""どの状態から始めても、登録とロールの付与まで動き、戻すと DB の全テーブルと Discord のロールが元のままになる"""
	_setup(env, kind)
	before = _state(env)

	for _ in range(2):  # 繰り返しても同じ
		_start(env)
		assert _role(env.call) == "pre_member"
		assert env.discord.roles["1"] == {TOPIC, BOT_ONLY, PRE}
		assert env.call("GET", "/api/v1/dev/state").json()["trial_active"] is True
		_register(env)
		assert _role(env.call) == "member"
		assert {MEMBER, LAW, B1, TOPIC, BOT_ONLY} <= env.discord.roles["1"]
		assert env.call("GET", "/api/v1/student/profile").json()["name"] == "見本"

		_finish(env)
		assert _state(env) == before
		assert _role(env.call) == kind.removesuffix("+paid")
		assert env.call("GET", "/api/v1/dev/state").json()["trial_active"] is False


@pytest.mark.parametrize("kind", ["none", "pre_member+paid", "member"])
def test_payment_can_be_recorded_while_trying(env, kind):
	"""未払いで始めると登録できず、支払いを記録すると登録できる。途中でやめても元に戻る"""
	_setup(env, kind)
	before = _state(env)
	_start(env, is_paid=False)
	assert env.call("POST", "/api/v1/student/validate-eligibility").json()["can_register"] is False
	register_paid_invitation("1", None, "999", AUDIT)
	_register(env)
	_finish(env)
	assert _state(env) == before

	_start(env, is_paid=False)
	_finish(env)
	assert _state(env) == before


def test_apparent_roles_can_be_used_while_trying(env):
	"""試している間の見かけの切り替えは DB を変えず、元に戻すと一緒に解除される"""
	_setup(env, "member")
	before = _state(env)
	_switch(env.call, "admin")
	_start(env)
	assert _role(env.call) == "pre_member"
	_switch(env.call, "admin")
	assert _role(env.call) == "admin"
	_finish(env)
	assert _role(env.call) == "member"
	assert _state(env) == before


def test_second_start_does_not_overwrite_snapshot(env):
	_setup(env, "member")
	before = _state(env)
	_start(env)
	_register(env)
	assert _start(env, status=409)["detail"]["code"] == "already_started"
	_finish(env)
	assert _state(env) == before
	assert _finish(env, status=409)["detail"]["code"] == "not_started"


def test_discord_failures_keep_snapshot(env, monkeypatch):
	"""Discord と通信できないときは、始める前なら何も変えず、戻す途中なら保存を残してやり直せる"""
	_setup(env, "member")
	before = _state(env)
	with monkeypatch.context() as m:
		m.setattr(dev_trial, "fetch_bot_role_control", AsyncMock(return_value=None))
		_start(env, status=502)
	roles = env.discord.roles.pop("1")
	assert _start(env, status=409)["detail"]["code"] == "not_in_server"
	env.discord.roles["1"] = roles
	assert _state(env) == before

	env.discord.fail = True
	assert "Discord のロールは変えられませんでした" in _start(env)["message"]
	env.discord.fail = False
	_register(env)
	env.discord.roles["1"].discard(MEMBER)
	during = _dump(env.url)
	env.discord.fail = True
	_finish(env, status=502)
	assert _dump(env.url) == during
	with monkeypatch.context() as m:
		m.setenv("DISCORD_GUILD_ID", "other")
		assert _finish(env, status=409)["detail"]["code"] == "guild_changed"
	env.discord.fail = False
	_finish(env)
	assert _state(env) == before


def test_restore_is_all_or_nothing(env):
	"""書き戻した結果が保存と一致しなければ、何も変えずに保存を残す"""
	_setup(env, "member")
	before = _state(env)
	_start(env)
	# 書き戻しても同じにならない行（表にない項目）を、保存に混ぜる
	_query(env.url, """UPDATE dev_trial_snapshots SET records = jsonb_set(records, '{role_member_assignments,1,unknown}', '"x"')""")
	during = _state(env)[0]
	assert _finish(env, status=409)["detail"]["code"] == "restore_mismatch"
	assert _state(env)[0] == during
	_query(env.url, "UPDATE dev_trial_snapshots SET records = records #- '{role_member_assignments,1,unknown}'")
	_finish(env)
	assert _state(env) == before


def test_changes_by_others_are_kept(env):
	"""試している間のほかの人の変更と、あとから結び付いた申請は消さない。消えたロールの割当は除いて戻す"""
	_setup(env, "member")
	_query(env.url, """
		UPDATE join_requests SET discord_id = NULL;
		INSERT INTO join_requests (id, email, name, form_type, status) VALUES ('j2', 'other@example.com', '見本2', 'aoyama-student', 'verified')
	""")
	payments = _query(env.url, "SELECT to_jsonb(p) FROM payments p ORDER BY id")
	_start(env)
	_query(env.url, """
		UPDATE join_requests SET person_id = (SELECT person_id FROM discord_accounts WHERE discord_id = '1') WHERE id = 'j2';
		DELETE FROM role_member_assignments WHERE role_id = 'r-topic'; DELETE FROM role_manifests WHERE role_id = 'r-topic'
	""")
	_save({MEMBER: {"added": [], "removed": ["3"]}})
	_finish(env)

	assert _query(env.url, "SELECT id, person_id IS NULL FROM join_requests ORDER BY id") == [("j1", False), ("j2", True)]
	assert _query(env.url, "SELECT discord_id FROM user_memberships ORDER BY 1") == [("1",)]
	assert _query(env.url, "SELECT to_jsonb(p) FROM payments p ORDER BY id") == payments
	assert _query(env.url, "SELECT role_id FROM role_member_assignments WHERE user_id = '1' ORDER BY 1") == [(B1,), (LAW,), (MEMBER,)]
	assert env.discord.roles["1"] == {MEMBER, LAW, B1, BOT_ONLY}


@pytest.mark.parametrize("user, code", [("1", "has_sub_accounts"), ("2", "sub_account")])
def test_owner_and_sub_account_cannot_start(env, user, code):
	"""サブアカウントとその持ち主は、もう片方の権限やロールが変わり、元に戻せなくなるため断る"""
	_setup(env, "owner")
	env.discord.roles["2"] = {SUB}
	before = _state(env)
	res = env.call("POST", "/api/v1/dev/trial", user, json={})
	assert (res.status_code, res.json()["detail"]["code"]) == (409, code)
	assert _state(env) == before


@pytest.mark.parametrize("is_paid", [True, False])
def test_admin_role_that_bot_cannot_remove(env, is_paid):
	"""Bot が外せない admin ロールを持つ人も、照合で admin に戻った後に、本来の手順で登録できる"""
	_setup(env, "admin")
	env.discord.unmanageable = frozenset({BOT_ONLY, ADMIN})
	before = _state(env)
	assert "見かけの権限も仮会員" in _start(env, is_paid)["message"]
	set_admin_membership("1", ADMIN in env.discord.roles["1"])  # 定期的な照合と同じ結果
	state = env.call("GET", "/api/v1/dev/state").json()
	assert (state["current_role"], state["is_paid"], state["real_role"]) == ("pre_member", is_paid, "admin")
	assert env.call("POST", "/api/v1/student/profile", json=PROFILE).status_code == (400 if is_paid else 403)
	if not is_paid:
		_switch(env.call, "admin")
		register_paid_invitation("1", None, "999", AUDIT)
		_switch(env.call, "pre_member", True)
	_register(env)
	assert _query(env.url, "SELECT membership_type FROM user_memberships WHERE discord_id = '1' ORDER BY 1") == [("admin",), ("member",)]
	_finish(env)
	assert _role(env.call) == "admin"
	assert _state(env) == before


@pytest.mark.parametrize("kind, user", [("none", "1"), ("pre_member", "1"), ("owner", "2")])
@pytest.mark.parametrize("apparent", ["member", "obog", "admin"])
def test_apparent_role_does_not_skip_registration_checks(env, kind, user, apparent):
	"""見かけだけが会員の人は、入会資格を満たさなければ、認証コードの送信も登録もできず、何も変わらない"""
	_setup(env, kind)
	env.discord.roles.setdefault(user, set())
	before = _state(env)
	_switch(env.call, apparent, sub=user)
	for path, body in (
		("otp/send", {"student_number": PROFILE["student_number"], "name": "見本"}), ("otp/verify", {"code": "000000"}), ("profile", PROFILE),
	):
		assert env.call("POST", f"/api/v1/student/{path}", user, json=body).status_code == 403, path
	assert env.discord.code is None
	assert _state(env) == before


@pytest.mark.parametrize("definition", ["TEXT", "TEXT NOT NULL DEFAULT 'x'"])
def test_columns_added_while_trying(env, definition):
	"""試している間に、マイグレーションで列が増えても元に戻せる"""
	_setup(env, "member")
	before = {t: _query(env.url, f"SELECT to_jsonb(t) FROM {t} t ORDER BY 1") for t, _, _ in dev_trial_repository._TABLES}
	_start(env)
	_register(env)
	try:
		for table in before:
			_query(env.url, f"ALTER TABLE {table} ADD COLUMN added_later {definition}")
		_finish(env)
		assert {t: _query(env.url, f"SELECT to_jsonb(t) - 'added_later' FROM {t} t ORDER BY 1") for t in before} == before
	finally:  # DB はほかのテストと共有する
		for table in before:
			_query(env.url, f"ALTER TABLE {table} DROP COLUMN IF EXISTS added_later")


def test_trial_is_not_available_outside_dev_or_before_migration(env, monkeypatch):
	_setup(env, "member")
	_query(env.url, "ALTER TABLE dev_trial_snapshots RENAME TO t_hidden")
	try:
		assert _start(env, status=409)["detail"]["code"] == "not_migrated"
		assert env.call("GET", "/api/v1/dev/state").json()["trial_active"] is False
	finally:
		_query(env.url, "ALTER TABLE t_hidden RENAME TO dev_trial_snapshots")
	before = _state(env)
	monkeypatch.setenv("FASTAPI_ENV", "production")
	_start(env, status=404)
	_finish(env, status=404)
	assert _state(env) == before


def test_every_table_with_personal_rows_is_covered(env):
	"""人や Discord ID の列を持つテーブルを足したら、保存の対象にするかをここで決める"""
	found = {row[0] for row in _query(env.url, """
		SELECT DISTINCT c.table_name FROM information_schema.columns c
		JOIN information_schema.tables t USING (table_schema, table_name)
		WHERE c.table_schema = 'public' AND t.table_type = 'BASE TABLE' AND c.column_name ~ '(person|discord|user)_id$'
	""")}
	# 試しても変わらないもの: ログイン・サーバーの名簿・使わなくなった表・保存そのもの・削除の記録。
	# 監査ログは残す。招待は、サブアカウントの持ち主が試せないため対象にしない
	sync_people.run(apply=True)
	excluded = {"users", "guild_members", "paid_invitations", "otp_records", "dev_trial_snapshots", "pre_member_removal_log"}
	excluded |= {"role_audit_logs", "sub_account_invites"}
	covered = {table for table, _, _ in dev_trial_repository._TABLES}
	assert found - excluded == covered - {"people"}
