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


def _detect(db_roles, discord_roles, baselines=(), membership_ids=frozenset(), bot_position=10):
	return detect_role_drift(
		db_roles, discord_roles, {r["role_id"]: r for r in baselines}, GUILD_ID, set(membership_ids), bot_position
	)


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


@pytest.mark.parametrize("discord_extra", [{"position": 10}, {"position": 11}, {"managed": True}])
def test_role_not_changed_by_push_is_not_detected(discord_extra):
	assert _detect([_role("11")], [_role("11", permissions=8, **discord_extra)]) == NO_DRIFT
	# DB にないロールも、push で削除できない
	assert _detect([], [_role("11", **discord_extra)]) == NO_DRIFT


def test_current_position_is_used_instead_of_saved_is_locked():
	# is_locked は push のときにしか更新されない。Bot を上に移した直後は、古い値のままになる
	result = _detect([_role("11", is_locked=True)], [_role("11", permissions=8, position=9)])
	assert result["changed"][0]["discord"] == {"permissions": 8}


def test_all_roles_are_checked_when_bot_position_is_unknown():
	result = _detect([_role("11")], [_role("11", permissions=8, position=99), _role("12", position=99)], bot_position=None)
	assert [r["role_id"] for r in result["changed"] + result["added"]] == ["11", "12"]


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
	await roles_api._save_push_baselines(result[7], result[8], result[4], result[5])

	# 反映できたロールだけを保存する。更新に失敗したロール・消したロール・managed は保存しない
	assert {rid: (r["name"], r["permissions"]) for rid, r in db.push_baselines.items()} == {
		"11": ("role", 1), "90": ("new", 0),
	}
	assert push_baseline_repository.fetch_push_baselines() == db.push_baselines


async def _push_with_discord_failure(monkeypatch, desired, actual):
	"""Discord でのロールの更新と削除がすべて失敗する push で、基準値を保存する"""
	for name in ("edit_guild_role", "delete_guild_role"):
		monkeypatch.setattr(roles_api, name, AsyncMock(side_effect=RuntimeError("failed")))
	result = await roles_api._sync_role_definitions(desired, actual, "token")
	assert result[6]
	await roles_api._save_push_baselines(result[7], result[8], result[4], result[5])


def _detect_with_saved_baselines(db_roles, discord_roles, bot_position=10):
	baselines = push_baseline_repository.fetch_push_baselines()
	return detect_role_drift(db_roles, discord_roles, baselines, GUILD_ID, set(), bot_position)


def _baseline(role):
	return {f: role[f] for f in push_baseline_repository.BASELINE_FIELDS}


@pytest.mark.asyncio
@pytest.mark.parametrize("has_baseline", [True, False])
async def test_drift_is_detected_again_after_failed_update(db, monkeypatch, has_baseline):
	desired, actual = [_role("11")], [_role("11", permissions=8)]
	if has_baseline:
		db.push_baselines["11"] = _baseline(_role("11"))
	before = _detect_with_saved_baselines(desired, actual)

	await _push_with_discord_failure(monkeypatch, desired, actual)

	assert before["changed"][0]["discord"] == {"permissions": 8}
	assert _detect_with_saved_baselines(desired, actual) == before


@pytest.mark.asyncio
async def test_drift_is_detected_after_bot_is_moved_above_role(db, monkeypatch):
	desired, actual = [_role("11", is_locked=True)], [_role("11", permissions=8, position=5)]
	db.push_baselines["11"] = _baseline(_role("11"))
	assert _detect_with_saved_baselines(desired, actual, bot_position=3) == NO_DRIFT

	await _push_with_discord_failure(monkeypatch, desired, actual)

	assert _detect_with_saved_baselines(desired, actual, bot_position=6)["changed"][0]["discord"] == {"permissions": 8}


@pytest.mark.asyncio
async def test_failed_deletion_keeps_whether_role_was_added_in_discord(db, monkeypatch):
	# 21 は画面で削除したロール（基準値がある）、22 は Discord で作られたロール
	db.push_baselines["21"] = _baseline(_role("21"))
	actual = [_role("21"), _role("22", name="added")]

	await _push_with_discord_failure(monkeypatch, [], actual)

	assert _detect_with_saved_baselines([], actual)["added"] == [{"role_id": "22", "name": "added"}]


@pytest.mark.asyncio
async def test_failure_to_save_baseline_does_not_stop_push(monkeypatch, caplog):
	def _fail(*args):
		raise RuntimeError("secret")

	monkeypatch.setattr(roles_api, "save_push_baselines", _fail)
	await roles_api._save_push_baselines({"11": _role("11")}, {"11": _role("11")}, set(), set())
	assert "failed to save the baselines" in caplog.text
	assert "secret" not in caplog.text


# --- API ---

@pytest.fixture
def client():
	yield TestClient(main.app)
	main.app.dependency_overrides.clear()


def _login(app_role):
	main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "discord_id": "1", "app_role": app_role}


@pytest.mark.parametrize("bot_member", [{"role_ids": ["99"]}, None, RuntimeError("secret")])
def test_preview_returns_drift(client, db, monkeypatch, caplog, bot_member):
	_login("admin")
	db.push_baselines["11"] = _baseline(_role("11"))
	monkeypatch.setattr(roles_api, "_get_token", lambda: "token")
	discord_roles = [_role("11", permissions=8), _role("99", managed=True, position=10)]
	monkeypatch.setattr(roles_api, "fetch_guild_roles", AsyncMock(return_value=discord_roles))
	monkeypatch.setattr(roles_api, "fetch_bot_guild_member", AsyncMock(side_effect=[bot_member]))
	monkeypatch.setattr(roles_api, "fetch_manifest", lambda: {"categories": [], "roles": [_role("11")]})

	res = client.get("/api/v1/roles/push/preview")

	assert res.status_code == 200
	assert res.json() == {**NO_DRIFT, "changed": [{"role_id": "11", "name": "role", "discord": {"permissions": 8}}]}
	assert db.writes() == []
	assert "secret" not in caplog.text


def test_preview_excludes_roles_above_bot(client, db, monkeypatch):
	_login("admin")
	monkeypatch.setattr(roles_api, "_get_token", lambda: "token")
	discord_roles = [_role("11", permissions=8, position=11), _role("12", position=12), _role("99", managed=True, position=10)]
	monkeypatch.setattr(roles_api, "fetch_guild_roles", AsyncMock(return_value=discord_roles))
	monkeypatch.setattr(roles_api, "fetch_bot_guild_member", AsyncMock(return_value={"role_ids": ["99"]}))
	monkeypatch.setattr(roles_api, "fetch_manifest", lambda: {"categories": [], "roles": [_role("11")]})

	assert client.get("/api/v1/roles/push/preview").json() == NO_DRIFT


def test_preview_requires_admin(client):
	_login("member")
	assert client.get("/api/v1/roles/push/preview").status_code == 403


def test_preview_returns_502_when_discord_fails(client, monkeypatch):
	_login("admin")
	monkeypatch.setattr(roles_api, "_get_token", lambda: "token")
	monkeypatch.setattr(roles_api, "fetch_guild_roles", AsyncMock(side_effect=RuntimeError("secret")))
	monkeypatch.setattr(roles_api, "fetch_bot_guild_member", AsyncMock(return_value=None))
	res = client.get("/api/v1/roles/push/preview")
	assert (res.status_code, res.json()) == (502, {"detail": "Failed to fetch roles from Discord"})
