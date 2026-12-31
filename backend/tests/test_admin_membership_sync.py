"""POST /members/internal/admin/sync のテスト（#252）

- admin の行を、通知の内容ではなく Discord API で取り直した状態に合わせる
- サーバーを抜けた人の admin の行は消す
- Discord から取得できないとき、ロールの設定が正しくないときは行を変更しない（サーバーを抜けた人は設定によらず消す）
- 退出の通知で admin の行がなければ、Discord に問い合わせない
- admin 以外の種別の行は変更しない
- 実際に変わったときだけ監査ログに記録する
- 「Discord から同期」と並行しても、古い状態で上書きしない
"""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import members as members_api
from app.api.v1 import roles as roles_api
from app.core import shared_secret
from app.db import membership_repository
from app.db.audit_repository import internal_audit_context
from app.services import admin_membership
from tests.fake_role_db import is_people_sql
from tests.request_factory import TEST_AUDIT

SECRET = "test-shared-secret-value"
PATH = "/api/v1/members/internal/admin/sync"
USER_ID = "300000000000000003"
ADMIN_ROLE = "role-admin"
ADMIN_ROLE_2 = "role-admin-2"


class _FakeConnection:
	"""set_admin_membership が発行する SQL だけを、メモリ上の user_memberships に対して処理する。"""

	def __init__(self) -> None:
		self.rows: set[tuple[str, str]] = set()
		self.audit: list[dict] = []
		self.commits = 0
		self._returned: tuple | None = None

	def __enter__(self):
		return self

	def __exit__(self, *args):
		return False

	def cursor(self):
		return self

	def execute(self, sql: str, params: tuple = ()):
		normalized = " ".join(sql.split())
		self._returned = None
		if is_people_sql(normalized):
			return
		if normalized.startswith("INSERT INTO user_memberships"):
			assert "ON CONFLICT (discord_id, membership_type) DO NOTHING RETURNING" in normalized
			if params not in self.rows:
				self.rows.add(params)
				self._returned = (params[0],)
		elif normalized.startswith("DELETE FROM user_memberships WHERE discord_id = %s AND membership_type = %s RETURNING"):
			if params in self.rows:
				self.rows.remove(params)
				self._returned = (params[0],)
		elif normalized.startswith("SELECT 1 FROM user_memberships WHERE discord_id = %s AND membership_type = ANY(%s)"):
			if any((params[0], m_type) in self.rows for m_type in params[1]):
				self._returned = (1,)
		elif normalized.startswith("INSERT INTO role_audit_logs"):
			_, operation, system, target_type, target_id, _, _, after, actor_sub, _ = params
			self.audit.append({
				"operation": operation, "system": system, "target_type": target_type, "target_id": target_id,
				"after": json.loads(after), "actor_sub": actor_sub,
			})
		else:
			raise AssertionError(f"unexpected SQL: {normalized}")

	def fetchone(self):
		return self._returned

	def fetchall(self):
		return []

	rowcount = 0

	def commit(self):
		self.commits += 1


@pytest.fixture
def db(monkeypatch):
	conn = _FakeConnection()
	monkeypatch.setattr(membership_repository, "_connect", lambda: conn)
	return conn


@pytest.fixture
def discord(monkeypatch):
	"""Discord API のモック。member の return_value にロールを入れて使う。"""
	monkeypatch.setattr(shared_secret, "SHARED_SECRET", SECRET)
	monkeypatch.setattr(members_api, "DISCORD_TOKEN", "token")
	monkeypatch.setattr(members_api, "DISCORD_GUILD_ID", "guild-1")
	monkeypatch.setenv("ADMIN_ROLE_IDS", f"{ADMIN_ROLE},{ADMIN_ROLE_2}")
	roles = AsyncMock(return_value=[{"role_id": r} for r in (ADMIN_ROLE, ADMIN_ROLE_2, "role-member")])
	member = AsyncMock(return_value={"user_id": USER_ID, "role_ids": []})
	monkeypatch.setattr(admin_membership, "fetch_guild_roles", roles)
	monkeypatch.setattr(admin_membership, "fetch_guild_member", member)

	class _Discord:
		fetch_roles = roles
		fetch_member = member

	return _Discord


def _post(body: dict | None = None, secret: str = SECRET):
	return TestClient(main.app).post(
		PATH, json=body or {"discord_id": USER_ID}, headers={"Authorization": f"Bearer {secret}"},
	)


@pytest.mark.parametrize("role_id", [ADMIN_ROLE, ADMIN_ROLE_2])
def test_adds_admin_row_when_role_is_granted(db, discord, role_id):
	discord.fetch_member.return_value = {"user_id": USER_ID, "role_ids": ["role-member", role_id]}

	res = _post()

	assert res.status_code == 200
	assert res.json() == {"ok": True, "discord_id": USER_ID, "is_admin": True, "changed": True}
	assert db.rows == {(USER_ID, "admin")}
	assert db.commits == 1
	assert db.audit == [{
		"operation": "admin_role_change", "system": "db", "target_type": "membership", "target_id": USER_ID,
		"after": {"added": ["admin"], "removed": []}, "actor_sub": "internal-service",
	}]


@pytest.mark.parametrize("member", [{"user_id": USER_ID, "role_ids": ["role-member"]}, None], ids=["role removed", "left"])
def test_removes_only_that_users_admin_row(db, discord, member):
	discord.fetch_member.return_value = member
	db.rows = {(USER_ID, "admin"), (USER_ID, "member"), ("other", "admin")}

	res = _post()

	assert res.json()["is_admin"] is False
	assert res.json()["changed"] is True
	assert db.rows == {(USER_ID, "member"), ("other", "admin")}
	assert [log["after"] for log in db.audit] == [{"added": [], "removed": ["admin"]}]


@pytest.mark.parametrize("is_admin", [True, False])
def test_does_not_write_audit_log_when_already_in_sync(db, discord, is_admin):
	discord.fetch_member.return_value = {"user_id": USER_ID, "role_ids": [ADMIN_ROLE] if is_admin else []}
	db.rows = {(USER_ID, "admin")} if is_admin else set()
	before = set(db.rows)

	res = _post()

	assert res.json()["changed"] is False
	assert db.rows == before
	assert db.audit == []


def test_uses_discord_state_instead_of_request_content(db, discord):
	"""通知に admin である旨が書かれていても使わず、Discord の状態に合わせる。"""
	db.rows = {(USER_ID, "admin")}

	res = _post({"discord_id": USER_ID, "is_admin": True, "role_ids": [ADMIN_ROLE]})

	assert res.json()["is_admin"] is False
	assert db.rows == set()


@pytest.mark.parametrize("failing", ["fetch_member", "fetch_roles"])
def test_keeps_row_when_discord_api_fails(db, discord, failing):
	getattr(discord, failing).side_effect = RuntimeError("secret detail")
	db.rows = {(USER_ID, "admin")}

	res = _post()

	assert res.status_code == 502
	assert "secret detail" not in res.text
	assert db.rows == {(USER_ID, "admin")}


@pytest.mark.parametrize("configured", ["", f"{ADMIN_ROLE},role-deleted"], ids=["not set", "not in discord"])
def test_keeps_row_when_admin_role_ids_are_wrong(db, discord, monkeypatch, configured):
	monkeypatch.setenv("ADMIN_ROLE_IDS", configured)
	db.rows = {(USER_ID, "admin")}

	res = _post()

	assert res.status_code == 400
	assert db.rows == {(USER_ID, "admin")}


@pytest.mark.parametrize("left_guild", [True, False])
@pytest.mark.parametrize("configured", ["", f"{ADMIN_ROLE},role-deleted"], ids=["not set", "not in discord"])
def test_removes_row_of_left_user_even_when_admin_role_ids_are_wrong(db, discord, monkeypatch, configured, left_guild):
	"""サーバーにいない人は、どのロールが設定されていても admin ではない。"""
	monkeypatch.setenv("ADMIN_ROLE_IDS", configured)
	discord.fetch_member.return_value = None
	db.rows = {(USER_ID, "admin"), ("other", "admin")}

	res = _post({"discord_id": USER_ID, "left_guild": left_guild})

	assert res.status_code == 200
	assert res.json()["changed"] is True
	assert db.rows == {("other", "admin")}


def test_keeps_row_of_left_user_when_guild_is_not_found(db, discord):
	"""サーバー ID の誤りでは、メンバーの取得も 404（None）になる。退出と取り違えて消さない。"""
	discord.fetch_member.return_value = None
	discord.fetch_roles.side_effect = RuntimeError("guild not found")
	db.rows = {(USER_ID, "admin")}

	res = _post({"discord_id": USER_ID, "left_guild": True})

	assert res.status_code == 502
	assert db.rows == {(USER_ID, "admin")}


def test_leave_without_admin_row_does_not_call_discord(db, discord):
	db.rows = {(USER_ID, "member"), ("other", "admin")}

	res = _post({"discord_id": USER_ID, "left_guild": True})

	assert res.json() == {"ok": True, "discord_id": USER_ID, "is_admin": False, "changed": False}
	assert db.rows == {(USER_ID, "member"), ("other", "admin")}
	discord.fetch_member.assert_not_awaited()
	discord.fetch_roles.assert_not_awaited()


def test_leave_notification_uses_discord_state_when_row_exists(db, discord):
	"""退出の通知が遅れて届き、すでに再参加して admin ロールを持っていれば、行を残す。"""
	discord.fetch_member.return_value = {"user_id": USER_ID, "role_ids": [ADMIN_ROLE]}
	db.rows = {(USER_ID, "admin")}

	res = _post({"discord_id": USER_ID, "left_guild": True})

	assert res.json()["is_admin"] is True
	assert db.rows == {(USER_ID, "admin")}


def test_rejects_wrong_secret(db, discord):
	res = _post(secret="wrong")

	assert res.status_code == 401
	discord.fetch_member.assert_not_awaited()


@pytest.mark.parametrize("discord_id", ["", "abc", "1/../2", "1\n"])
def test_rejects_non_numeric_discord_id(db, discord, discord_id):
	res = _post({"discord_id": discord_id})

	assert res.status_code == 422
	discord.fetch_member.assert_not_awaited()


@pytest.fixture
def fresh_lock(monkeypatch):
	"""待ちが発生した asyncio.Lock は、そのイベントループでしか使えない。ループはテストごとに変わるため、作り直す。"""
	lock = asyncio.Lock()
	monkeypatch.setattr(admin_membership, "admin_membership_lock", lock)
	monkeypatch.setattr(roles_api, "admin_membership_lock", lock)


@pytest.mark.asyncio
async def test_concurrent_notifications_end_with_latest_discord_state(db, discord, fresh_lock):
	"""付与の通知の処理中に外されても、最後は Discord の状態（admin でない）になる。"""
	current = {"roles": [ADMIN_ROLE]}
	fetched = asyncio.Event()

	async def fetch(*_args, **_kwargs):
		role_ids = list(current["roles"])
		if not fetched.is_set():
			fetched.set()
			# 1 件目は古い状態を読んだあとで遅れる
			await asyncio.sleep(0.05)
		return {"user_id": USER_ID, "role_ids": role_ids}

	discord.fetch_member.side_effect = fetch
	audit = internal_audit_context("test")
	first = asyncio.create_task(admin_membership.sync_admin_membership("guild-1", "token", USER_ID, audit))
	await fetched.wait()
	current["roles"] = []
	await admin_membership.sync_admin_membership("guild-1", "token", USER_ID, audit)
	await first

	assert db.rows == set()


@pytest.mark.asyncio
async def test_leave_during_grant_removes_row_added_later(db, discord, fresh_lock):
	"""付与の処理中に届いた退出の通知は、付与が行を追加したあとで行の有無を確認する。"""
	fetched, release = asyncio.Event(), asyncio.Event()

	async def fetch(*_args, **_kwargs):
		if fetched.is_set():
			return None
		fetched.set()
		await release.wait()
		return {"user_id": USER_ID, "role_ids": [ADMIN_ROLE]}

	discord.fetch_member.side_effect = fetch
	audit = internal_audit_context("test")
	grant = asyncio.create_task(admin_membership.sync_admin_membership("guild-1", "token", USER_ID, audit))
	await fetched.wait()
	leave = asyncio.create_task(
		admin_membership.sync_admin_membership("guild-1", "token", USER_ID, audit, left_guild=True)
	)
	await asyncio.sleep(0.01)
	release.set()
	await asyncio.gather(grant, leave)

	assert db.rows == set()


@pytest.mark.asyncio
async def test_notification_waits_for_members_sync(db, discord, fresh_lock, monkeypatch):
	"""「Discord から同期」の処理中に届いた通知は、同期が終わってから処理する。"""
	started, release = asyncio.Event(), asyncio.Event()

	async def slow_sync(_principal, _audit):
		started.set()
		await release.wait()
		db.rows.add((USER_ID, "admin"))  # 外される前に取得した古い状態を書く
		return {}

	monkeypatch.setattr(roles_api, "_sync_members", slow_sync)
	sync = asyncio.create_task(roles_api.sync_members_from_discord(_principal={}, audit=TEST_AUDIT))
	await started.wait()
	notified = asyncio.create_task(
		admin_membership.sync_admin_membership("guild-1", "token", USER_ID, internal_audit_context("test"))
	)
	await asyncio.sleep(0.01)
	discord.fetch_member.assert_not_awaited()
	release.set()
	await asyncio.gather(sync, notified)

	assert db.rows == set()
