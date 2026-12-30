"""ロールの全体の並び順と、Bot の最上位ロール以上のロール（is_locked）の更新のテスト（#327）"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.api.v1 import roles as roles_api
from app.core.role_order import position_at_bottom, sort_roles
from app.db import manifest_repository
from app.db.audit_repository import AuditContext
from tests.fake_role_db import FakeRoleDB

AUDIT = AuditContext("req-1", "sub-1", "1", "push")


def _category(id, display_order, name="cat"):
	return {"id": id, "name": name, "display_order": display_order}


def _role(role_id, position, category_id=None, is_locked=False, name="role"):
	return {"role_id": role_id, "name": name, "position": position, "category_id": category_id, "is_locked": is_locked}


def _ids(roles):
	return [r["role_id"] for r in roles]


def test_sort_roles_by_locked_category_and_position():
	categories = [_category("c2", 1), _category("c1", 0)]
	roles = [
		_role("none", 99), _role("c2-low", 1, "c2"), _role("c2-high", 50, "c2"), _role("c1-role", -3, "c1"),
		_role("bot", 10, "c2", is_locked=True), _role("admin", 11, is_locked=True), _role("unknown", 98, "deleted"),
	]
	assert _ids(sort_roles(categories, roles)) == ["admin", "bot", "c1-role", "c2-high", "c2-low", "none", "unknown"]


def test_sort_roles_is_stable_for_same_values():
	categories = [_category("c2", 0, "い"), _category("c1", 0, "ろ")]
	roles = [_role("3", 1, "c1"), _role("2", 1, "c2", name="b"), _role("1", 1, "c2", name="b"), _role("4", 1, "c2", name="a")]
	expected = ["4", "1", "2", "3"]
	assert _ids(sort_roles(categories, roles)) == expected
	assert _ids(sort_roles(reversed(categories), reversed(roles))) == expected


def test_position_at_bottom_ignores_locked_and_other_categories():
	roles = [_role("a", 5, "c1"), _role("b", 3, "c1"), _role("c", 1, "c1", is_locked=True), _role("d", 0, "c2")]
	assert position_at_bottom(roles, "c1") == 2
	assert position_at_bottom(roles, "c2") == -1
	assert position_at_bottom(roles, None) == 1


# --- is_locked の更新 ---

@pytest.fixture
def db(monkeypatch):
	fake = FakeRoleDB()
	monkeypatch.setattr(manifest_repository, "_connect", fake.connect)
	fake.add_category("c1")
	for role_id, position, locked in (("admin", 6, True), ("bot", 5, True), ("a", 4, False), ("b", 3, False)):
		fake.add_role(role_id, category_id="c1", position=position, is_locked=locked)
	return fake


def _state(db):
	return {rid: (r["is_locked"], r["position"]) for rid, r in db.roles.items()}


def test_no_write_when_discord_order_is_same(db):
	before = _state(db)
	# Discord の position の値がずれていても、順序が同じなら変えない
	manifest_repository.update_locked_roles({"admin": 20, "bot": 15, "a": 2, "b": 1}, 15, AUDIT)
	assert _state(db) == before
	assert db.audit_logs == []


def test_locked_roles_follow_discord_order(db):
	manifest_repository.update_locked_roles({"admin": 7, "bot": 8, "a": 2, "b": 1}, 7, AUDIT)
	assert _state(db) == {"admin": (True, 7), "bot": (True, 8), "a": (False, 4), "b": (False, 3)}
	assert {log["target_id"] for log in db.audit_logs} == {"admin", "bot"}


def test_role_moved_above_bot_becomes_locked(db):
	manifest_repository.update_locked_roles({"admin": 9, "b": 8, "bot": 7, "a": 1}, 7, AUDIT)
	assert _ids(sort_roles([_category("c1", 0)], db.roles.values())) == ["admin", "b", "bot", "a"]


def test_role_moved_below_bot_goes_to_bottom_of_category(db):
	manifest_repository.update_locked_roles({"bot": 7, "admin": 3, "a": 2, "b": 1}, 7, AUDIT)
	assert _state(db)["admin"] == (False, 2)
	assert db.audit_logs[0]["after"] == {"is_locked": False, "position": 2}


def test_role_missing_in_discord_is_not_changed(db):
	manifest_repository.update_locked_roles({"bot": 7, "a": 2, "b": 1}, 7, AUDIT)
	assert _state(db)["admin"] == (True, 6)


def test_deadlock_is_retried_once(db):
	db.deadlock_on = "UPDATE role_manifests SET is_locked"
	db.deadlocks = 1

	manifest_repository.update_locked_roles({"admin": 7, "bot": 8, "a": 2, "b": 1}, 7, AUDIT)

	assert db.rollbacks == 1
	assert _state(db) == {"admin": (True, 7), "bot": (True, 8), "a": (False, 4), "b": (False, 3)}
	# 1 回目の監査ログはロールバックされ、二重に残らない
	assert sorted(log["target_id"] for log in db.audit_logs) == ["admin", "bot"]


def test_saving_role_does_not_change_is_locked(db):
	row = {**db.roles["admin"], "is_locked": False, "name": "changed"}
	manifest_repository.patch_manifest_db([], [], [row], [], {}, AUDIT)
	assert (db.roles["admin"]["name"], db.roles["admin"]["is_locked"]) == ("changed", True)


# --- push ---

@pytest.mark.asyncio
@pytest.mark.parametrize("bot_member", [None, {"role_ids": []}, RuntimeError("secret")])
async def test_push_keeps_locked_roles_when_bot_position_is_unknown(monkeypatch, caplog, bot_member):
	monkeypatch.setattr(roles_api, "fetch_bot_guild_member", AsyncMock(side_effect=[bot_member]))
	monkeypatch.setattr(roles_api, "update_locked_roles", lambda *args: pytest.fail("must not update"))

	await roles_api._refresh_locked_roles([{"role_id": "bot", "position": 3}], "token", AUDIT)

	assert "secret" not in caplog.text


@pytest.mark.asyncio
async def test_push_refreshes_locked_roles_by_top_role_of_bot(monkeypatch):
	calls = []
	monkeypatch.setattr(roles_api, "DISCORD_GUILD_ID", "guild")
	monkeypatch.setattr(roles_api, "fetch_bot_guild_member", AsyncMock(return_value={"role_ids": ["bot", "tool"]}))
	monkeypatch.setattr(roles_api, "update_locked_roles", lambda *args: calls.append(args))
	roles = [{"role_id": r, "position": p} for r, p in (("guild", 0), ("a", 1), ("bot", 2), ("tool", 3))]

	await roles_api._refresh_locked_roles(roles, "token", AUDIT)

	assert calls == [({"a": 1, "bot": 2, "tool": 3}, 3, AUDIT)]


@pytest.mark.asyncio
async def test_push_sends_category_order(monkeypatch):
	reorder = AsyncMock()
	monkeypatch.setattr(roles_api, "reorder_guild_roles", reorder)
	roles = [_role("13", 9, "c2"), _role("12", 1, "c1"), _role("11", 5), _role("14", 2, is_locked=True)]
	actual = {r["role_id"]: r for r in roles}

	await roles_api._reorder_roles(roles, actual, set(), "token", None, [_category("c1", 0), _category("c2", 1)])

	assert reorder.await_args.args[2] == [
		{"id": role_id, "position": i} for i, role_id in enumerate(["11", "13", "12", "14"], start=1)
	]
