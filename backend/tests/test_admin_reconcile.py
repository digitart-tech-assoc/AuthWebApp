"""POST /members/internal/admin/reconcile のテスト（#404）

- 全員分の admin の行を Discord の状態に合わせる。ほかの種別の行は変更しない
- Discord から取得できないとき、メンバーが 0 件のときは行を変更しない
- ADMIN_ROLE_IDS の設定が正しくないときは、サーバーにいない人の行だけを消す
- 実際に変わった行だけ監査ログに記録する
- 1 人分の通知と並行しても、古い状態で上書きしない
"""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import members as members_api
from app.core import shared_secret
from app.db import membership_repository
from app.db.audit_repository import internal_audit_context
from app.services import admin_membership
from tests.fake_role_db import is_people_sql

SECRET = "test-shared-secret-value"
PATH = "/api/v1/members/internal/admin/reconcile"
ADMIN_ROLE = "role-admin"
ADMIN_ROLE_2 = "role-admin-2"


class _FakeConnection:
	"""admin の行を変える処理が発行する SQL だけを、メモリ上の user_memberships に対して処理する。"""

	def __init__(self) -> None:
		self.rows: set[tuple[str, str]] = set()
		self.audit: list[tuple[str, str, dict]] = []
		self.commits = 0
		self._result: list[tuple] = []

	def __enter__(self):
		return self

	def __exit__(self, *args):
		return False

	def cursor(self):
		return self

	def execute(self, sql: str, params: tuple = ()):
		normalized = " ".join(sql.split())
		self._result = []
		if is_people_sql(normalized):
			return
		if normalized == "SELECT discord_id FROM user_memberships WHERE membership_type = %s":
			self._result = [(d,) for d, m_type in self.rows if m_type == params[0]]
		elif normalized == "DELETE FROM user_memberships WHERE membership_type = %s AND discord_id = ANY(%s)":
			self.rows -= {(d, params[0]) for d in params[1]}
		elif normalized.startswith("DELETE FROM user_memberships WHERE discord_id = %s AND membership_type = %s"):
			if params in self.rows:
				self.rows.remove(params)
				self._result = [(params[0],)]
		elif normalized.startswith("INSERT INTO user_memberships"):
			if params not in self.rows:
				self.rows.add(params)
				self._result = [(params[0],)]
		elif normalized.startswith("INSERT INTO role_audit_logs"):
			self.audit.append((params[1], params[4], json.loads(params[7])))
		else:
			raise AssertionError(f"unexpected SQL: {normalized}")

	def fetchall(self):
		return self._result

	rowcount = 0

	def fetchone(self):
		return self._result[0] if self._result else None

	def commit(self):
		self.commits += 1


def _member(user_id: str, *role_ids: str) -> dict:
	return {"user_id": user_id, "role_ids": list(role_ids)}


@pytest.fixture
def db(monkeypatch):
	conn = _FakeConnection()
	monkeypatch.setattr(membership_repository, "_connect", lambda: conn)
	return conn


@pytest.fixture
def discord(monkeypatch):
	"""Discord API のモック。サーバーには 1（admin）・2（admin でない）・3（2 つ目の admin ロール）がいる。"""
	monkeypatch.setattr(shared_secret, "SHARED_SECRET", SECRET)
	monkeypatch.setattr(members_api, "DISCORD_TOKEN", "token")
	monkeypatch.setattr(members_api, "DISCORD_GUILD_ID", "guild-1")
	monkeypatch.setenv("ADMIN_ROLE_IDS", f"{ADMIN_ROLE},{ADMIN_ROLE_2}")
	# 待ちが発生した asyncio.Lock は、そのイベントループでしか使えないため、テストごとに作り直す
	monkeypatch.setattr(admin_membership, "admin_membership_lock", asyncio.Lock())

	class _Discord:
		fetch_members = AsyncMock(return_value=[
			_member("1", "role-member", ADMIN_ROLE), _member("2", "role-member"), _member("3", ADMIN_ROLE_2),
		])
		fetch_member = AsyncMock()
		fetch_roles = AsyncMock(return_value=[{"role_id": r} for r in (ADMIN_ROLE, ADMIN_ROLE_2, "role-member")])

	monkeypatch.setattr(admin_membership, "fetch_all_guild_members", _Discord.fetch_members)
	monkeypatch.setattr(admin_membership, "fetch_guild_member", _Discord.fetch_member)
	monkeypatch.setattr(admin_membership, "fetch_guild_roles", _Discord.fetch_roles)
	return _Discord


def _post(secret: str = SECRET):
	return TestClient(main.app).post(PATH, headers={"Authorization": f"Bearer {secret}"})


def test_matches_admin_rows_to_discord(db, discord):
	# 2 はロールを外された人、9 はサーバーを抜けた人
	db.rows = {("1", "admin"), ("2", "admin"), ("9", "admin"), ("2", "member"), ("9", "obog")}

	res = _post()

	assert res.status_code == 200
	assert res.json() == {"ok": True, "admin_roles_valid": True, "added": 1, "removed": 2}
	assert db.rows == {("1", "admin"), ("3", "admin"), ("2", "member"), ("9", "obog")}
	assert db.commits == 1
	assert db.audit == [
		("admin_reconcile", "3", {"added": ["admin"], "removed": []}),
		("admin_reconcile", "2", {"added": [], "removed": ["admin"]}),
		("admin_reconcile", "9", {"added": [], "removed": ["admin"]}),
	]


def test_does_not_write_audit_log_when_already_in_sync(db, discord):
	db.rows = {("1", "admin"), ("3", "admin")}

	assert _post().json() == {"ok": True, "admin_roles_valid": True, "added": 0, "removed": 0}
	assert db.rows == {("1", "admin"), ("3", "admin")}
	assert db.audit == []


@pytest.mark.parametrize("configured", ["", f"{ADMIN_ROLE},role-deleted"], ids=["not set", "not in discord"])
def test_only_removes_left_users_when_admin_role_ids_are_wrong(db, discord, monkeypatch, configured):
	monkeypatch.setenv("ADMIN_ROLE_IDS", configured)
	db.rows = {("2", "admin"), ("9", "admin")}

	res = _post()

	assert res.json() == {"ok": True, "admin_roles_valid": False, "added": 0, "removed": 1}
	assert db.rows == {("2", "admin")}


def test_role_deleted_while_fetching_members_does_not_remove_rows(db, discord):
	"""メンバーの取得中に admin ロールが削除されると、誰もロールを持たない結果になる。全員の行を消さない。"""
	async def fetch_members(*_args):
		discord.fetch_roles.return_value = [{"role_id": "role-member"}]
		return [_member("1", "role-member")]

	discord.fetch_members.side_effect = fetch_members
	db.rows = {("1", "admin")}

	assert _post().json()["admin_roles_valid"] is False
	assert db.rows == {("1", "admin")}


@pytest.mark.parametrize("failing", ["fetch_members", "fetch_roles"])
def test_keeps_rows_when_discord_api_fails(db, discord, failing):
	getattr(discord, failing).side_effect = RuntimeError("secret detail")
	db.rows = {("2", "admin"), ("9", "admin")}

	res = _post()

	assert res.status_code == 502
	assert "secret detail" not in res.text
	assert db.rows == {("2", "admin"), ("9", "admin")}


def test_keeps_rows_when_discord_returns_no_members(db, discord):
	discord.fetch_members.return_value = []
	db.rows = {("1", "admin")}

	assert _post().status_code == 502
	assert db.rows == {("1", "admin")}


def test_rejects_wrong_secret(db, discord):
	assert _post(secret="wrong").status_code == 401
	discord.fetch_members.assert_not_awaited()


@pytest.mark.asyncio
async def test_notification_during_reconcile_ends_with_latest_state(db, discord):
	"""照合が古い状態を取得したあとで admin を外されても、あとから処理する通知で外れる。"""
	fetched, release = asyncio.Event(), asyncio.Event()

	async def fetch_members(*_args):
		fetched.set()
		await release.wait()
		return [_member("1", ADMIN_ROLE)]

	discord.fetch_members.side_effect = fetch_members
	discord.fetch_member.return_value = _member("1")
	audit = internal_audit_context("test")
	reconcile = asyncio.create_task(admin_membership.reconcile_admins("guild-1", "token", audit))
	await fetched.wait()
	notified = asyncio.create_task(admin_membership.sync_admin_membership("guild-1", "token", "1", audit))
	await asyncio.sleep(0.01)
	discord.fetch_member.assert_not_awaited()
	release.set()
	await asyncio.gather(reconcile, notified)

	assert db.rows == set()
