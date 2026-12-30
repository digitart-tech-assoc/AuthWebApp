"""Discord で直接付け外しするロール（③）の割当を、マニフェストの保存で変更できないことのテスト（#251）

- Bot より上のロール・managed ロールの割当が実際に変わる保存は 403 で拒否し、すべてロールバックする
- 割当が変わらない場合は拒否しない
- GET /manifest は会員種別のロールに membership_type を、Bot が操作できるロールに bot_manageable を付けて返す（#213）
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import manifest as manifest_api
from app.api.v1 import roles as roles_api
from app.core.auth import get_current_principal
from app.core.exceptions import ProtectedRoleAssignmentError
from app.db import guild_repository, manifest_repository
from app.db.audit_repository import AuditContext, get_audit_context
from tests.fake_role_db import FakeRoleDB

AUDIT = AuditContext(request_id="req-1", actor_sub="sub-1", actor_discord_id="111", operation="manifest_patch")
GUILD_ID = "guild"
ADMIN_ROLE = "role-admin"
BOT_ROLE = "role-bot"


@pytest.fixture
def db(monkeypatch):
	fake = FakeRoleDB()
	monkeypatch.setattr(manifest_repository, "_connect", fake.connect)
	monkeypatch.setattr(guild_repository, "_connect", fake.connect)
	return fake


def _add(*user_ids):
	return {"added": list(user_ids), "removed": []}


def _remove(*user_ids):
	return {"added": [], "removed": list(user_ids)}


def _role(role_id, **kwargs):
	row = {
		"role_id": role_id, "name": role_id, "color": "#000000", "hoist": False, "mentionable": False,
		"permissions": 0, "position": 1, "category_id": None, "is_our_bot": False,
	}
	row.update(kwargs)
	return row


# --- リポジトリ ---

def test_patch_rejects_change_of_protected_role_and_rolls_back(db):
	db.add_role("r1", name="before")
	db.assign(ADMIN_ROLE, "100")

	with pytest.raises(ProtectedRoleAssignmentError):
		manifest_repository.patch_manifest_db(
			[], [], [_role("r1", name="after")], [], {ADMIN_ROLE: _remove("100"), "role-game": _add("200")}, AUDIT,
			protected_role_ids=frozenset({ADMIN_ROLE}),
		)

	assert db.members_of(ADMIN_ROLE) == {"100"}
	assert db.members_of("role-game") == set()
	assert db.roles["r1"]["name"] == "before"
	assert db.audit_logs == []


def test_patch_allows_protected_role_without_actual_change(db):
	db.assign(ADMIN_ROLE, "100")

	manifest_repository.patch_manifest_db(
		[], [], [], [], {ADMIN_ROLE: _add("100"), "role-game": _add("200")}, AUDIT,
		protected_role_ids=frozenset({ADMIN_ROLE}),
	)

	assert db.members_of("role-game") == {"200"}


def test_put_rejects_change_of_protected_role(db):
	with pytest.raises(ProtectedRoleAssignmentError):
		manifest_repository.replace_manifest(
			[], [], {BOT_ROLE: ["100"]}, AUDIT, protected_role_ids=frozenset({BOT_ROLE}),
		)

	assert db.members_of(BOT_ROLE) == set()


# --- 対象のロールの判定 ---

def _discord_role(role_id, position, managed=False):
	return {"role_id": role_id, "name": role_id, "position": position, "managed": managed}


async def _protected(roles, bot_member):
	with patch.object(roles_api, "DISCORD_GUILD_ID", GUILD_ID), \
		patch.object(roles_api, "DISCORD_TOKEN", "token"), \
		patch.object(roles_api, "fetch_guild_roles", AsyncMock(return_value=roles)), \
		patch.object(roles_api, "fetch_bot_guild_member", AsyncMock(return_value=bot_member)):
		return await roles_api.fetch_protected_role_ids()


@pytest.mark.asyncio
async def test_protected_roles_are_roles_bot_cannot_manage():
	roles = [
		_discord_role(GUILD_ID, 0),
		_discord_role("role-game", 1),
		_discord_role("role-member", 2),
		_discord_role("role-integration", 3, managed=True),
		_discord_role(BOT_ROLE, 4),
		_discord_role(ADMIN_ROLE, 5),
	]

	protected = await _protected(roles, {"user_id": "bot", "role_ids": [BOT_ROLE, "role-integration"]})

	assert protected == {GUILD_ID, "role-integration", BOT_ROLE, ADMIN_ROLE}


@pytest.mark.asyncio
async def test_all_roles_are_protected_when_bot_role_is_unknown():
	roles = [_discord_role("role-game", 1), _discord_role(ADMIN_ROLE, 5)]

	protected = await _protected(roles, None)

	assert protected == {"role-game", ADMIN_ROLE}


# --- エンドポイント ---

@pytest.fixture
def client():
	main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "sub-1", "discord_id": "111", "app_role": "admin"}
	main.app.dependency_overrides[get_audit_context] = lambda: AuditContext("fixed-req", "sub-1", "111")
	yield TestClient(main.app)
	main.app.dependency_overrides.clear()


def _raise_protected(*_args, **_kwargs):
	raise ProtectedRoleAssignmentError(ADMIN_ROLE)


def test_patch_endpoint_returns_403_for_protected_role(client, monkeypatch):
	monkeypatch.setattr(manifest_api, "fetch_protected_role_ids", AsyncMock(return_value=frozenset({ADMIN_ROLE})))
	monkeypatch.setattr(manifest_api, "patch_manifest_db", _raise_protected)

	res = client.patch("/api/v1/manifest", json={"role_assignment_changes": {ADMIN_ROLE: _remove("100")}})

	assert res.status_code == 403
	assert res.json()["detail"] == {
		"code": "protected_role_assignment",
		"message": f"ロール {ADMIN_ROLE} は Discord で直接付け外しするロールのため、割当を変更できません",
		"role_id": ADMIN_ROLE,
	}


def test_put_endpoint_returns_403_for_protected_role(client, monkeypatch):
	monkeypatch.setattr(manifest_api, "fetch_protected_role_ids", AsyncMock(return_value=frozenset({ADMIN_ROLE})))
	monkeypatch.setattr(manifest_api, "replace_manifest", _raise_protected)

	res = client.put("/api/v1/manifest", json={"role_assignments": {ADMIN_ROLE: []}})

	assert res.status_code == 403


def test_patch_endpoint_passes_protected_role_ids(client, monkeypatch):
	calls = []
	monkeypatch.setattr(manifest_api, "fetch_protected_role_ids", AsyncMock(return_value=frozenset({ADMIN_ROLE})))
	monkeypatch.setattr(manifest_api, "patch_manifest_db", lambda *args, **kwargs: calls.append(kwargs))

	res = client.patch("/api/v1/manifest", json={"role_assignment_changes": {"role-game": _add("100")}})

	assert res.status_code == 200
	assert calls == [{"protected_role_ids": frozenset({ADMIN_ROLE})}]


def test_patch_without_assignments_does_not_call_discord(client, monkeypatch):
	fetch = AsyncMock(return_value=frozenset())
	monkeypatch.setattr(manifest_api, "fetch_protected_role_ids", fetch)
	monkeypatch.setattr(manifest_api, "patch_manifest_db", lambda *args, **kwargs: None)

	res = client.patch("/api/v1/manifest", json={"upsert_roles": [_role("r1")]})

	assert res.status_code == 200
	fetch.assert_not_awaited()


def test_patch_endpoint_returns_502_when_discord_fetch_fails(client, monkeypatch):
	saved = []
	monkeypatch.setattr(roles_api, "DISCORD_TOKEN", "token")
	monkeypatch.setattr(roles_api, "fetch_guild_roles", AsyncMock(side_effect=RuntimeError("boom")))
	monkeypatch.setattr(roles_api, "fetch_bot_guild_member", AsyncMock(return_value=None))
	monkeypatch.setattr(manifest_api, "patch_manifest_db", lambda *args, **kwargs: saved.append(args))

	res = client.patch("/api/v1/manifest", json={"role_assignment_changes": {"role-game": _add("100")}})

	assert res.status_code == 502
	assert res.json()["detail"]["code"] == "discord_unavailable"
	assert saved == []


def test_patch_endpoint_returns_502_when_bot_member_fetch_fails(client, monkeypatch):
	monkeypatch.setattr(roles_api, "DISCORD_TOKEN", "token")
	monkeypatch.setattr(roles_api, "fetch_guild_roles", AsyncMock(return_value=[]))
	monkeypatch.setattr(roles_api, "fetch_bot_guild_member", AsyncMock(side_effect=RuntimeError("boom")))
	monkeypatch.setattr(manifest_api, "patch_manifest_db", lambda *args, **kwargs: pytest.fail("must not save"))

	res = client.patch("/api/v1/manifest", json={"role_assignment_changes": {"role-game": _add("100")}})

	assert res.status_code == 502
	assert res.json()["detail"]["code"] == "discord_unavailable"


def test_protected_role_is_rejected_before_membership_update(db, monkeypatch):
	# 保護対象の拒否は、会員種別の更新より先に効く（admin ロールの割当の変更で種別の行が変わらない）
	monkeypatch.setenv("MEMBER_ROLE_IDS", "role-member")
	db.add_membership("100", "member")
	db.assign("role-member", "100")

	with pytest.raises(ProtectedRoleAssignmentError):
		manifest_repository.patch_manifest_db(
			[], [], [], [], {"role-member": _remove("100"), ADMIN_ROLE: _add("100")}, AUDIT,
			protected_role_ids=frozenset({ADMIN_ROLE}),
		)

	assert db.membership_types_of("100") == {"member"}
	assert db.members_of("role-member") == {"100"}


def test_get_manifest_returns_membership_type(client, monkeypatch):
	monkeypatch.setenv("MEMBER_ROLE_IDS", "role-member")
	monkeypatch.setenv("ADMIN_ROLE_IDS", ADMIN_ROLE)
	monkeypatch.setattr(manifest_api, "fetch_manifest", lambda: {
		"categories": [],
		"roles": [_role("role-member"), _role(ADMIN_ROLE), _role("role-game")],
	})

	res = client.get("/api/v1/manifest")

	assert res.status_code == 200
	types = {r["role_id"]: r["membership_type"] for r in res.json()["roles"]}
	assert types == {"role-member": "member", ADMIN_ROLE: "admin", "role-game": None}


def _discord_role(role_id, position, permissions=0, managed=False):
	return {"role_id": role_id, "position": position, "permissions": permissions, "managed": managed}


def _get_bot_control(client, monkeypatch, discord_roles, bot_member):
	monkeypatch.setenv("ADMIN_ROLE_IDS", ADMIN_ROLE)
	monkeypatch.setenv("MEMBER_ROLE_IDS", "role-member")
	monkeypatch.setattr(roles_api, "_get_token", lambda: "token")
	monkeypatch.setattr(roles_api, "DISCORD_GUILD_ID", GUILD_ID)
	monkeypatch.setattr(roles_api, "fetch_guild_roles", AsyncMock(side_effect=[discord_roles]))
	monkeypatch.setattr(roles_api, "fetch_bot_guild_member", AsyncMock(side_effect=[bot_member]))
	monkeypatch.setattr(manifest_api, "fetch_manifest", lambda: {
		"categories": [], "roles": [_role(r) for r in (ADMIN_ROLE, "role-tool", "role-middle", BOT_ROLE, "role-game", "draft-1", "role-member")],
	})

	res = client.get("/api/v1/manifest")

	assert res.status_code == 200
	body = res.json()
	manageable, movable = (
		{r["role_id"] for r in body["roles"] if r[key]} for key in ("bot_manageable", "bot_movable")
	)
	# is_locked は、Discord で Bot の最上位ロール以上のロールだけ（Discord にないロールと、特定できないときは false）
	positions = {r["role_id"]: r["position"] for r in discord_roles} if isinstance(discord_roles, list) else {}
	bot_role_ids = bot_member["role_ids"] if isinstance(bot_member, dict) else []
	bot_position = max((positions[r] for r in bot_role_ids if r in positions), default=None)
	assert {r["role_id"] for r in body["roles"] if r["is_locked"]} == {
		r["role_id"] for r in body["roles"] if bot_position is not None and positions.get(r["role_id"], -1) >= bot_position
	}
	return manageable, movable, body["bot_permissions"]


DISCORD_ROLES = [
	_discord_role(GUILD_ID, 0, permissions=1), _discord_role("role-game", 1, permissions=64),
	_discord_role(BOT_ROLE, 2, permissions=2, managed=True), _discord_role("role-middle", 3),
	_discord_role("role-tool", 4, permissions=4), _discord_role(ADMIN_ROLE, 5, permissions=8),
]


def test_get_manifest_judges_by_top_role_and_all_permissions_of_bot(client, monkeypatch):
	# Bot に付いた統合ロールより上のロール（role-tool）が基準になる。Discord にない一般のロール（draft-1）は push で
	# 作られるため操作できるが、会員種別のロール（role-member）は作り直されないため操作できない
	manageable, movable, permissions = _get_bot_control(
		client, monkeypatch, DISCORD_ROLES, {"role_ids": [BOT_ROLE, "role-tool"]},
	)
	assert manageable == {"role-game", "role-middle", "draft-1"}
	# Bot より下の managed ロール（統合ロール）は、並び替えだけできる
	assert movable == {"role-game", "role-middle", "draft-1", BOT_ROLE}
	# @everyone・統合ロール・role-tool の権限の和
	assert permissions == 1 | 2 | 4


def test_missing_admin_role_is_not_operable(client, monkeypatch):
	roles = [r for r in DISCORD_ROLES if r["role_id"] != ADMIN_ROLE]
	manageable, movable, _ = _get_bot_control(client, monkeypatch, roles, {"role_ids": [BOT_ROLE, "role-tool"]})
	assert ADMIN_ROLE not in manageable | movable


@pytest.mark.parametrize(("discord_roles", "bot_member"), [
	(DISCORD_ROLES, None),
	(DISCORD_ROLES, {"role_ids": []}),
	(RuntimeError("secret"), {"role_ids": [BOT_ROLE]}),
	(DISCORD_ROLES, RuntimeError("secret")),
])
def test_get_manifest_locks_all_roles_when_bot_position_is_unknown(client, monkeypatch, caplog, discord_roles, bot_member):
	assert _get_bot_control(client, monkeypatch, discord_roles, bot_member) == (set(), set(), None)
	assert "secret" not in caplog.text


def test_get_manifest_does_not_wait_for_slow_discord(client, monkeypatch):
	async def _slow(*args, **kwargs):
		await asyncio.sleep(30)

	monkeypatch.setattr(roles_api, "BOT_ROLE_CONTROL_TIMEOUT_SECONDS", 0.01)
	monkeypatch.setattr(roles_api, "_get_token", lambda: "token")
	monkeypatch.setattr(roles_api, "fetch_guild_roles", _slow)
	monkeypatch.setattr(roles_api, "fetch_bot_guild_member", _slow)
	monkeypatch.setattr(manifest_api, "fetch_manifest", lambda: {"categories": [], "roles": [_role("role-game")]})

	res = client.get("/api/v1/manifest")

	assert res.json()["bot_permissions"] is None
	assert res.json()["roles"][0]["bot_manageable"] is False
	assert res.json()["roles"][0]["bot_movable"] is False


BOT_MEMBER = {"role_ids": [BOT_ROLE]}


@pytest.fixture
def discord(monkeypatch):
	"""Discord への問い合わせの回数を数える。応答は discord.gate が開くまで返さない"""
	state = SimpleNamespace(calls=0, error=None, gate=None, now=0.0)

	async def _fetch_roles(*args, **kwargs):
		state.calls += 1
		if state.gate is not None:
			await state.gate.wait()
		if state.error is not None:
			raise state.error
		return DISCORD_ROLES

	monkeypatch.setattr(roles_api, "_get_token", lambda: "token")
	monkeypatch.setattr(roles_api, "DISCORD_GUILD_ID", GUILD_ID)
	monkeypatch.setattr(roles_api, "fetch_guild_roles", _fetch_roles)
	monkeypatch.setattr(roles_api, "fetch_bot_guild_member", AsyncMock(return_value=BOT_MEMBER))
	monkeypatch.setattr(roles_api, "_bot_role_control_clock", lambda: state.now)
	return state


def test_bot_role_control_is_fetched_once_for_concurrent_requests(discord):
	async def run():
		discord.gate = asyncio.Event()
		requests = [asyncio.create_task(roles_api.fetch_bot_role_control()) for _ in range(50)]
		await asyncio.sleep(0)
		# 途中で切断した人がいても、ほかの人の取得は止めない
		requests[0].cancel()
		await asyncio.sleep(0)
		discord.gate.set()
		return await asyncio.gather(*requests[1:])

	results = asyncio.run(run())

	assert discord.calls == 1
	assert all(r is not None and r == results[0] for r in results)


def test_bot_role_control_is_reused_until_it_expires(discord):
	async def run():
		await roles_api.fetch_bot_role_control()
		discord.now = roles_api.BOT_ROLE_CONTROL_CACHE_SECONDS - 0.1
		await roles_api.fetch_bot_role_control()
		assert discord.calls == 1
		discord.now = roles_api.BOT_ROLE_CONTROL_CACHE_SECONDS
		await roles_api.fetch_bot_role_control()
		assert discord.calls == 2

	asyncio.run(run())


def test_failure_to_fetch_bot_role_control_is_not_reused(discord):
	async def run():
		discord.error = RuntimeError("secret")
		assert await roles_api.fetch_bot_role_control() is None
		discord.error = None
		assert await roles_api.fetch_bot_role_control() is not None

	asyncio.run(run())


def test_bot_role_control_fetched_after_timeout_is_used_next(discord, monkeypatch):
	monkeypatch.setattr(roles_api, "BOT_ROLE_CONTROL_TIMEOUT_SECONDS", 0.01)

	async def run():
		discord.gate = asyncio.Event()
		assert await roles_api.fetch_bot_role_control() is None
		discord.gate.set()
		for _ in range(5):
			await asyncio.sleep(0)
		assert await roles_api.fetch_bot_role_control() is not None

	asyncio.run(run())
	assert discord.calls == 1


def test_result_fetched_before_clearing_is_not_reused(discord):
	# push の前に始まった取得の結果を、push の後に使わない
	async def run():
		discord.gate = asyncio.Event()
		before = asyncio.create_task(roles_api.fetch_bot_role_control())
		await asyncio.sleep(0)
		roles_api.clear_bot_role_control_cache()
		discord.gate.set()
		assert await before is not None
		await roles_api.fetch_bot_role_control()

	asyncio.run(run())
	assert discord.calls == 2
