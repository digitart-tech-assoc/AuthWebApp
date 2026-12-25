"""Discord で直接変更されたロールの検出（GET /api/v1/roles/push/preview）と、基準値の保存のテスト（#323）"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import roles as roles_api
from app.core.auth import get_current_principal
from app.db import push_baseline_repository
from app.services.role_drift import detect_role_drift
from tests.fake_role_db import FakeRoleDB

GUILD_ID = "1000"
NO_DRIFT = {"changed": [], "added": [], "removed": []}


def _role(role_id, **kwargs):
	return {
		"role_id": role_id, "name": "role", "color": "#000000", "hoist": False, "mentionable": False,
		"permissions": 0, "position": 1, "managed": False, "is_locked": False, **kwargs,
	}


def _detect(db_roles, discord_roles, baselines=(), membership_ids=frozenset()):
	return detect_role_drift(db_roles, discord_roles, {r["role_id"]: r for r in baselines}, GUILD_ID, set(membership_ids))


def test_detects_permissions_changed_in_discord():
	# #226 の再現: Discord で直接変えた権限が、DB の古い値で上書きされる
	result = _detect([_role("11", name="advisor")], [_role("11", name="advisor", permissions=8)], [_role("11", name="advisor")])
	assert result == {**NO_DRIFT, "changed": [{"role_id": "11", "name": "advisor", "discord": {"permissions": 8}}]}


def test_role_edited_only_in_app_is_not_detected():
	# DB だけが変わり、Discord は基準値のまま（前の push が失敗したときなど）
	assert _detect([_role("11", permissions=8, name="new")], [_role("11")], [_role("11")]) == NO_DRIFT


def test_only_fields_changed_in_discord_are_returned():
	result = _detect([_role("11", name="edited")], [_role("11", hoist=True, color="#FFFFFF")], [_role("11", color="#ffffff")])
	assert result["changed"][0]["discord"] == {"hoist": True}


def test_change_same_as_db_is_not_detected():
	assert _detect([_role("11", permissions=8)], [_role("11", permissions=8)], [_role("11")]) == NO_DRIFT


def test_role_without_baseline_is_compared_with_db():
	assert _detect([_role("11")], [_role("11", mentionable=True)])["changed"][0]["discord"] == {"mentionable": True}


@pytest.mark.parametrize(("db_extra", "discord_extra"), [({"is_locked": True}, {}), ({}, {"managed": True})])
def test_role_not_changed_by_push_is_not_detected(db_extra, discord_extra):
	assert _detect([_role("11", **db_extra)], [_role("11", permissions=8, **discord_extra)]) == NO_DRIFT


def test_added_roles_exclude_everyone_managed_and_failed_deletion():
	discord = [_role(GUILD_ID), _role("20", managed=True), _role("21"), _role("22", name="added")]
	assert _detect([], discord, [_role("21")]) == {**NO_DRIFT, "added": [{"role_id": "22", "name": "added"}]}


def test_removed_roles_exclude_draft_and_tell_membership_roles():
	db_roles = [_role("draft-1"), _role("11"), _role("61", name="member")]
	assert _detect(db_roles, [], [_role("11")], {"61"})["removed"] == [
		{"role_id": "11", "name": "role", "recreated": True},
		{"role_id": "61", "name": "member", "recreated": False},
	]


# --- 基準値の保存 ---

@pytest.fixture
def db(monkeypatch):
	fake = FakeRoleDB()
	monkeypatch.setattr(push_baseline_repository, "_connect", fake.connect)
	monkeypatch.setattr(roles_api, "DISCORD_GUILD_ID", GUILD_ID)
	return fake


@pytest.mark.asyncio
async def test_sync_result_is_saved_as_baseline(db, monkeypatch):
	async def _edit(guild_id, role_id, *args, **kwargs):
		if role_id == "12":
			raise RuntimeError("failed")

	monkeypatch.setattr(roles_api, "edit_guild_role", _edit)
	monkeypatch.setattr(roles_api, "delete_guild_role", AsyncMock())
	monkeypatch.setattr(roles_api, "create_guild_role", AsyncMock(return_value=_role("90", name="new")))
	monkeypatch.setattr(roles_api, "update_role_id", lambda *args: None)
	monkeypatch.setattr(roles_api, "record_discord_audit_safely", AsyncMock())
	db.push_baselines["old"] = {}
	desired = [_role("11", permissions=1), _role("12", permissions=2), _role("draft-1", name="new")]
	actual = [_role(GUILD_ID), _role("11"), _role("12", permissions=8), _role("13"), _role("14", managed=True)]

	result = await roles_api._sync_role_definitions(desired, actual, "token")
	await roles_api._save_push_baselines(result[7], result[5])

	# 更新できたロールは反映した値、失敗したロールは Discord に残っている値。消したロールと managed は残さない
	assert {rid: (r["name"], r["permissions"]) for rid, r in db.push_baselines.items()} == {
		"11": ("role", 1), "12": ("role", 8), "90": ("new", 0),
	}
	assert push_baseline_repository.fetch_push_baselines() == db.push_baselines


@pytest.mark.asyncio
async def test_failure_to_save_baseline_does_not_stop_push(monkeypatch, caplog):
	def _fail(*args):
		raise RuntimeError("secret")

	monkeypatch.setattr(roles_api, "save_push_baselines", _fail)
	await roles_api._save_push_baselines({"11": _role("11")}, set())
	assert "failed to save the baselines" in caplog.text
	assert "secret" not in caplog.text


# --- API ---

@pytest.fixture
def client():
	yield TestClient(main.app)
	main.app.dependency_overrides.clear()


def _login(app_role):
	main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "discord_id": "1", "app_role": app_role}


def test_preview_returns_drift(client, db, monkeypatch):
	_login("admin")
	db.push_baselines["11"] = {f: _role("11")[f] for f in push_baseline_repository.BASELINE_FIELDS}
	monkeypatch.setattr(roles_api, "_get_token", lambda: "token")
	monkeypatch.setattr(roles_api, "fetch_guild_roles", AsyncMock(return_value=[_role("11", permissions=8)]))
	monkeypatch.setattr(roles_api, "fetch_manifest", lambda: {"categories": [], "roles": [_role("11")]})

	res = client.get("/api/v1/roles/push/preview")

	assert res.status_code == 200
	assert res.json() == {**NO_DRIFT, "changed": [{"role_id": "11", "name": "role", "discord": {"permissions": 8}}]}
	assert db.writes() == []


def test_preview_requires_admin(client):
	_login("member")
	assert client.get("/api/v1/roles/push/preview").status_code == 403


def test_preview_returns_502_when_discord_fails(client, monkeypatch):
	_login("admin")
	monkeypatch.setattr(roles_api, "_get_token", lambda: "token")
	monkeypatch.setattr(roles_api, "fetch_guild_roles", AsyncMock(side_effect=RuntimeError("secret")))
	res = client.get("/api/v1/roles/push/preview")
	assert (res.status_code, res.json()) == (502, {"detail": "Failed to fetch roles from Discord"})
