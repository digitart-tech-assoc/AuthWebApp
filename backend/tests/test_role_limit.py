"""ロール数の上限のテスト（#235）

- self-create: マニフェストのロール数が ROLE_SELF_CREATE_TOTAL_LIMIT 以上なら、Discord に作成する前に 409 で拒否する
- manifest PUT / PATCH: 保存後のロール数が DISCORD_GUILD_ROLE_LIMIT を超えるなら、保存せずに 400 で拒否する
- Push: Discord がロール数の上限（30005）を返したら、決まった文言のエラーと role_limit_reached を返す
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import HTTPException

from app.api.v1 import manifest as manifest_api
from app.api.v1 import roles as roles_api
from app.core.config import DISCORD_ERROR_MAX_GUILD_ROLES, DISCORD_GUILD_ROLE_LIMIT, ROLE_SELF_CREATE_TOTAL_LIMIT
from app.core.exceptions import RoleLimitExceededError
from app.db import audit_repository, guild_repository, manifest_repository
from app.db.audit_repository import AuditContext
from app.services import discord_client
from app.services.discord_client import DiscordAPIError
from tests.fake_role_db import FakeRoleDB

CREATOR = {"sub": "sub-1", "discord_id": "500", "app_role": "member"}
ADMIN = {"sub": "sub-admin", "discord_id": "111", "app_role": "admin"}
AUDIT = AuditContext("req-1", "sub-1", "500")
NEW_ROLE_ID = "900000"
GUILD_ID = "1000"


@pytest.fixture
def db(monkeypatch):
	fake = FakeRoleDB()
	for module in (audit_repository, guild_repository, manifest_repository):
		monkeypatch.setattr(module, "_connect", fake.connect)
	fake.add_category("cat-game", "ゲーム")
	return fake


def _fill_roles(db: FakeRoleDB, count: int) -> None:
	"""マニフェストのロールを count 個にする。"""
	for i in range(count):
		db.add_role(str(10000 + i), f"role-{i}", category_id="cat-game", position=i + 1)


def _role(role_id: str, **kwargs) -> dict:
	row = {
		"role_id": role_id, "name": role_id, "color": "#000000", "hoist": False, "mentionable": False,
		"permissions": 0, "position": 1, "category_id": None, "is_our_bot": False,
	}
	row.update(kwargs)
	return row


def _limit_error() -> DiscordAPIError:
	return DiscordAPIError("Failed to create role: HTTP 400", 400, DISCORD_ERROR_MAX_GUILD_ROLES)


# --- self-create ---

def _created(payload: dict) -> dict:
	return {
		"role_id": NEW_ROLE_ID, "name": payload["name"], "color": "#3498db", "hoist": payload["hoist"],
		"mentionable": payload["mentionable"], "permissions": int(payload["permissions"]), "position": 1,
	}


async def _self_create(db: FakeRoleDB, *, create=None, delete=None):
	create = create or AsyncMock(side_effect=lambda guild_id, token, payload: _created(payload))
	delete = delete or AsyncMock()
	manifest = lambda: {"categories": list(db.categories.values()), "roles": list(db.roles.values())}  # noqa: E731
	with patch.object(roles_api, "_get_token", return_value="token"), \
		patch.object(roles_api, "fetch_manifest", side_effect=manifest), \
		patch.object(roles_api, "create_guild_role", new=create), \
		patch.object(roles_api, "delete_guild_role", new=delete), \
		patch.object(roles_api, "_move_created_role", new=AsyncMock()), \
		patch.object(roles_api, "add_role_to_member", new=AsyncMock()), \
		patch.object(roles_api, "remove_role_from_member", new=AsyncMock()):
		payload = roles_api.SelfCreateRolePayload(name="Splatoon", color="#3498DB", category_id="cat-game")
		return await roles_api.self_create_role(payload, CREATOR, audit=AUDIT)


def _assert_role_limit_409(exc: HTTPException, limit: int) -> None:
	assert exc.status_code == 409
	assert exc.detail["code"] == "role_limit_exceeded"
	assert exc.detail["limit"] == limit


@pytest.mark.asyncio
async def test_self_create_allowed_just_below_limit(db):
	_fill_roles(db, ROLE_SELF_CREATE_TOTAL_LIMIT - 1)

	result = await _self_create(db)

	assert result["ok"] is True
	assert len(db.roles) == ROLE_SELF_CREATE_TOTAL_LIMIT


@pytest.mark.asyncio
async def test_self_create_rejected_at_limit_before_discord(db):
	_fill_roles(db, ROLE_SELF_CREATE_TOTAL_LIMIT)
	create = AsyncMock()

	with pytest.raises(HTTPException) as exc_info:
		await _self_create(db, create=create)

	_assert_role_limit_409(exc_info.value, ROLE_SELF_CREATE_TOTAL_LIMIT)
	create.assert_not_called()
	assert len(db.roles) == ROLE_SELF_CREATE_TOTAL_LIMIT


@pytest.mark.asyncio
async def test_self_create_rechecks_limit_when_saving_and_deletes_discord_role(db):
	# 検証のあと、保存までの間に並行する作成で上限に達した
	_fill_roles(db, ROLE_SELF_CREATE_TOTAL_LIMIT - 1)

	def add_concurrently(guild_id, token, payload):
		db.add_role("99999", "other", category_id="cat-game")
		return _created(payload)

	delete = AsyncMock()
	with pytest.raises(HTTPException) as exc_info:
		await _self_create(db, create=AsyncMock(side_effect=add_concurrently), delete=delete)

	_assert_role_limit_409(exc_info.value, ROLE_SELF_CREATE_TOTAL_LIMIT)
	delete.assert_awaited_once_with(roles_api.DISCORD_GUILD_ID, NEW_ROLE_ID, "token")
	assert NEW_ROLE_ID not in db.roles


@pytest.mark.asyncio
async def test_self_create_maps_discord_role_limit_error_to_409(db):
	# マニフェストに無いロールが Discord にあり、Discord 側で先に上限に達した
	with pytest.raises(HTTPException) as exc_info:
		await _self_create(db, create=AsyncMock(side_effect=_limit_error()))

	_assert_role_limit_409(exc_info.value, DISCORD_GUILD_ROLE_LIMIT)
	assert NEW_ROLE_ID not in db.roles


@pytest.mark.parametrize(("count", "rejected"), [
	(ROLE_SELF_CREATE_TOTAL_LIMIT - 1, False),
	(ROLE_SELF_CREATE_TOTAL_LIMIT, True),
])
def test_insert_member_created_role_boundary(db, count, rejected):
	_fill_roles(db, count)
	role = _role(NEW_ROLE_ID, name="new", category_id="cat-game")

	if rejected:
		with pytest.raises(RoleLimitExceededError):
			manifest_repository.insert_member_created_role(role, AUDIT)
		assert NEW_ROLE_ID not in db.roles
		assert db.audit_logs == []
	else:
		manifest_repository.insert_member_created_role(role, AUDIT)
		assert NEW_ROLE_ID in db.roles


# --- manifest PUT ---

def _roles(count: int) -> list[dict]:
	return [_role(str(20000 + i), position=i + 1) for i in range(count)]


@pytest.mark.parametrize(("count", "rejected"), [
	(DISCORD_GUILD_ROLE_LIMIT, False),
	(DISCORD_GUILD_ROLE_LIMIT + 1, True),
])
def test_replace_manifest_boundary(db, count, rejected):
	db.add_role("old")
	if rejected:
		with pytest.raises(RoleLimitExceededError):
			manifest_repository.replace_manifest([], _roles(count), {}, AUDIT)
		assert set(db.roles) == {"old"}
		assert db.writes() == []
	else:
		manifest_repository.replace_manifest([], _roles(count), {}, AUDIT)
		assert len(db.roles) == count


@pytest.mark.asyncio
async def test_put_manifest_over_limit_returns_400_without_discord(db):
	payload = manifest_api.ManifestPut(roles=_roles(DISCORD_GUILD_ROLE_LIMIT + 1), role_assignments={"20000": ["100"]})
	fetch = AsyncMock(return_value=frozenset())

	with patch.object(manifest_api, "fetch_protected_role_ids", fetch), pytest.raises(HTTPException) as exc_info:
		await manifest_api.put_manifest(payload, ADMIN, audit=AUDIT)

	assert exc_info.value.status_code == 400
	assert exc_info.value.detail["code"] == "role_limit_exceeded"
	assert exc_info.value.detail["limit"] == DISCORD_GUILD_ROLE_LIMIT
	fetch.assert_not_called()
	assert db.roles == {}


@pytest.mark.asyncio
async def test_put_manifest_at_limit_is_saved(db):
	payload = manifest_api.ManifestPut(roles=_roles(DISCORD_GUILD_ROLE_LIMIT))

	await manifest_api.put_manifest(payload, ADMIN, audit=AUDIT)

	assert len(db.roles) == DISCORD_GUILD_ROLE_LIMIT


# --- manifest PATCH ---

@pytest.mark.parametrize(("existing", "rejected"), [
	(DISCORD_GUILD_ROLE_LIMIT - 1, False),
	(DISCORD_GUILD_ROLE_LIMIT, True),
])
def test_patch_adding_role_boundary(db, existing, rejected):
	_fill_roles(db, existing)
	db.add_role("10000", "edited-before", category_id="cat-game")
	new_role = _role("new-role")

	if rejected:
		with pytest.raises(RoleLimitExceededError):
			manifest_repository.patch_manifest_db([], [], [new_role, _role("10000", name="edited-after")], [], {}, AUDIT)
		# すべてロールバックする
		assert "new-role" not in db.roles
		assert db.roles["10000"]["name"] == "edited-before"
		assert len(db.roles) == existing
		assert db.audit_logs == []
	else:
		manifest_repository.patch_manifest_db([], [], [new_role], [], {}, AUDIT)
		assert len(db.roles) == DISCORD_GUILD_ROLE_LIMIT


def test_patch_editing_existing_roles_at_limit_is_allowed(db):
	_fill_roles(db, DISCORD_GUILD_ROLE_LIMIT)

	manifest_repository.patch_manifest_db([], [], [_role("10000", name="renamed")], [], {}, AUDIT)

	assert db.roles["10000"]["name"] == "renamed"


def test_patch_replacing_role_at_limit_is_allowed(db):
	# 1 つ削除して 1 つ追加する（件数は変わらない）
	_fill_roles(db, DISCORD_GUILD_ROLE_LIMIT)

	manifest_repository.patch_manifest_db([], [], [_role("new-role")], ["10000"], {}, AUDIT)

	assert "new-role" in db.roles
	assert len(db.roles) == DISCORD_GUILD_ROLE_LIMIT


def test_patch_reducing_roles_over_limit_is_allowed(db):
	# 何らかの理由で上限を超えている場合も、減らす保存は拒否しない
	_fill_roles(db, DISCORD_GUILD_ROLE_LIMIT + 2)

	manifest_repository.patch_manifest_db([], [], [_role("new-role")], ["10000", "10001"], {}, AUDIT)

	assert len(db.roles) == DISCORD_GUILD_ROLE_LIMIT + 1


@pytest.mark.asyncio
async def test_patch_manifest_over_limit_returns_400(db):
	_fill_roles(db, DISCORD_GUILD_ROLE_LIMIT)
	payload = manifest_api.ManifestPatch(upsert_roles=[manifest_api.Role(**_role("new-role"))])

	with pytest.raises(HTTPException) as exc_info:
		await manifest_api.patch_manifest(payload, ADMIN, audit=AUDIT)

	assert exc_info.value.status_code == 400
	assert exc_info.value.detail["code"] == "role_limit_exceeded"
	assert exc_info.value.detail["limit"] == DISCORD_GUILD_ROLE_LIMIT
	assert "new-role" not in db.roles


# --- Push ---

@pytest.mark.asyncio
async def test_sync_reports_role_limit_error_with_fixed_message(db):
	with patch.object(roles_api, "DISCORD_GUILD_ID", GUILD_ID), \
		patch.object(roles_api, "create_guild_role", new_callable=AsyncMock, side_effect=_limit_error()), \
		patch.object(roles_api, "delete_guild_role", new_callable=AsyncMock):
		result = await roles_api._sync_role_definitions([_role("draft-1")], [], "token", AUDIT)

	errors = result[6]
	assert errors == [f"Failed to create role draft-1 ({roles_api.PUSH_ERROR_ROLE_LIMIT_REACHED})"]


@pytest.mark.asyncio
async def test_sync_keeps_exception_description_for_other_errors(db):
	with patch.object(roles_api, "DISCORD_GUILD_ID", GUILD_ID), \
		patch.object(roles_api, "create_guild_role", new_callable=AsyncMock, side_effect=DiscordAPIError("x", 403, 50013)), \
		patch.object(roles_api, "delete_guild_role", new_callable=AsyncMock):
		result = await roles_api._sync_role_definitions([_role("draft-1")], [], "token", AUDIT)

	assert result[6] == ["Failed to create role draft-1 (DiscordAPIError HTTP 403)"]


@pytest.mark.asyncio
async def test_sync_deletes_before_creating(db):
	# 上限ちょうどで 1 つ削除して 1 つ追加する保存を、削除前の作成が 30005 で失敗せずに反映する
	calls: list[str] = []

	async def create(guild_id, token, payload, **kwargs):
		calls.append("create")
		return {**_role("new-real-id"), "managed": False}

	async def delete(guild_id, role_id, token, **kwargs):
		calls.append(f"delete {role_id}")

	actual = [{**_role("old"), "managed": False}, {**_role("keep"), "managed": False}]
	with patch.object(roles_api, "DISCORD_GUILD_ID", GUILD_ID), 		patch.object(roles_api, "create_guild_role", new=create), 		patch.object(roles_api, "delete_guild_role", new=delete), 		patch.object(roles_api, "edit_guild_role", new_callable=AsyncMock):
		result = await roles_api._sync_role_definitions([_role("keep"), _role("draft-1")], actual, "token", AUDIT)

	assert calls == ["delete old", "create"]
	assert result[1] == 1  # created
	assert result[2] == 1  # deleted
	assert result[6] == []


@pytest.mark.parametrize(("sync_errors", "expected"), [
	([f"Failed to create role draft-1 ({roles_api.PUSH_ERROR_ROLE_LIMIT_REACHED})"], True),
	(["Failed to create role draft-1 (DiscordAPIError HTTP 403)"], False),
	([], False),
])
@pytest.mark.asyncio
async def test_push_returns_role_limit_reached(sync_errors, expected):
	with patch.object(roles_api, "_get_token", return_value="token"), \
		patch.object(roles_api, "DISCORD_GUILD_ID", GUILD_ID), \
		patch.object(roles_api, "fetch_manifest", return_value={"roles": []}), \
		patch.object(roles_api, "fetch_guild_roles", new_callable=AsyncMock, return_value=[]), \
		patch.object(roles_api, "_refresh_locked_roles", new_callable=AsyncMock), \
		patch.object(roles_api, "_save_push_baselines", new_callable=AsyncMock), \
		patch.object(
			roles_api, "_sync_role_definitions",
			new_callable=AsyncMock,
			return_value=(0, 0, 0, 0, set(), set(), sync_errors, {}, {}),
		), \
		patch.object(roles_api, "_reorder_roles", new_callable=AsyncMock, return_value=(0, [])), \
		patch.object(roles_api, "_apply_role_assignment_diffs", new_callable=AsyncMock, return_value=(0, 0, 0, [])), \
		patch.object(roles_api, "_notify_bot_to_reconcile", new_callable=AsyncMock, return_value=True):
		result = await roles_api.push_roles_to_discord({}, AUDIT)

	assert result["role_limit_reached"] is expected
	assert result["ok"] is (not sync_errors)


# --- Discord クライアント ---

@pytest.mark.parametrize(("body", "expected_code"), [
	({"message": "Maximum number of guild roles reached (250)", "code": DISCORD_ERROR_MAX_GUILD_ROLES}, DISCORD_ERROR_MAX_GUILD_ROLES),
	({"message": "Missing Permissions", "code": 50013}, 50013),
	({"message": "x", "code": True}, None),
	(None, None),
])
@pytest.mark.asyncio
async def test_create_guild_role_raises_discord_api_error_with_code(body, expected_code):
	request = httpx.Request("POST", f"{discord_client.DISCORD_API_BASE}/guilds/{GUILD_ID}/roles")
	response = (
		httpx.Response(400, json=body, request=request) if body is not None
		else httpx.Response(400, text="bad request", request=request)
	)
	with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=response):
		with pytest.raises(DiscordAPIError) as exc_info:
			await discord_client.create_guild_role(GUILD_ID, "token", {"name": "x"})

	assert exc_info.value.status_code == 400
	assert exc_info.value.discord_code == expected_code
