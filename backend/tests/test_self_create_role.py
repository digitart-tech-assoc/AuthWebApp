"""member によるロール作成（POST /api/v1/roles/self-create）のテスト（#227）"""
from __future__ import annotations

import inspect
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.v1 import roles as roles_api
from app.core.auth import require_member
from app.core.config import MEMBERSHIP_ROLE_NAMES, ROLE_SELF_CREATE_RATE_LIMIT
from app.db import audit_repository, guild_repository, manifest_repository
from app.db.audit_repository import AuditContext
from app.db.manifest_repository import normalize_role_name
from tests.fake_role_db import FakeRoleDB

CREATOR = {"sub": "sub-1", "discord_id": "500", "app_role": "member"}
OTHER_MEMBER = {"sub": "sub-2", "discord_id": "600", "app_role": "member"}
NEW_ROLE_ID = "900"


@pytest.fixture
def db(monkeypatch):
	fake = FakeRoleDB()
	for module in (audit_repository, guild_repository, manifest_repository):
		monkeypatch.setattr(module, "_connect", fake.connect)
	fake.add_category("cat-game", "ゲーム")
	fake.add_category("cat-skill", "スキル")
	fake.add_category("cat-info", "会員情報", is_restricted=True)
	# 予約名だが is_restricted が付いていないカテゴリ
	fake.add_category("cat-grade", "学年")
	fake.add_role("11", "Minecraft", category_id="cat-game", position=3)
	fake.add_role("12", "Python", category_id="cat-skill", position=2)
	return fake


def _manifest(db: FakeRoleDB) -> dict:
	return {"categories": list(db.categories.values()), "roles": list(db.roles.values())}


def _audit() -> AuditContext:
	return AuditContext("req-1", "sub-1", "500")


def _payload(**kwargs) -> roles_api.SelfCreateRolePayload:
	return roles_api.SelfCreateRolePayload(**{"name": "Splatoon", "color": "#3498DB", "category_id": "cat-game", **kwargs})


def _created(payload: dict) -> dict:
	"""create_guild_role の戻り値（Discord の応答を変換した形）"""
	return {
		"role_id": NEW_ROLE_ID, "name": payload["name"], "color": "#3498db", "hoist": payload["hoist"],
		"mentionable": payload["mentionable"], "permissions": int(payload["permissions"]), "position": 1,
	}


def _discord_roles(*role_ids: str) -> list[dict]:
	"""下から上の順に並べたロール ID から、fetch_guild_roles の戻り値を作る"""
	return [{"role_id": roles_api.DISCORD_GUILD_ID, "position": 0}] + [
		{"role_id": role_id, "position": i} for i, role_id in enumerate(role_ids, start=1)
	]


class _Discord:
	"""roles_api が呼ぶ Discord API のモックをまとめる"""

	def __init__(self, *, create_error=None, add_error=None, roles=None):
		# 作成後の Discord のロール一覧（作成したロールは最下部にある）
		self.fetch_roles = AsyncMock(return_value=roles if roles is not None else _discord_roles(NEW_ROLE_ID, "12", "11", "role-bot"))
		self.fetch_bot = AsyncMock(return_value={"role_ids": ["role-bot"]})
		self.reorder = AsyncMock()
		self.create = AsyncMock(side_effect=create_error or (lambda guild_id, token, payload: _created(payload)))
		self.delete = AsyncMock()
		self.add = AsyncMock(side_effect=add_error)
		self.remove = AsyncMock()

	def patches(self, db: FakeRoleDB):
		return [
			patch.object(roles_api, "_get_token", return_value="token"),
			patch.object(roles_api, "fetch_manifest", side_effect=lambda: _manifest(db)),
			patch.object(roles_api, "create_guild_role", new=self.create),
			patch.object(roles_api, "delete_guild_role", new=self.delete),
			patch.object(roles_api, "fetch_guild_roles", new=self.fetch_roles),
			patch.object(roles_api, "fetch_bot_guild_member", new=self.fetch_bot),
			patch.object(roles_api, "reorder_guild_roles", new=self.reorder),
			patch.object(roles_api, "add_role_to_member", new=self.add),
			patch.object(roles_api, "remove_role_from_member", new=self.remove),
		]


async def _self_create(db, discord: _Discord | None = None, payload=None, principal=CREATOR):
	discord = discord or _Discord()
	patches = discord.patches(db)
	for p in patches:
		p.start()
	try:
		return await roles_api.self_create_role(payload or _payload(), principal, audit=_audit())
	finally:
		for p in reversed(patches):
			p.stop()


def _db_order(db: FakeRoleDB) -> list[str]:
	"""マニフェストのロール ID を上から順に返す。position の重複がないことも確認する"""
	positions = [r["position"] for r in db.roles.values()]
	assert len(set(positions)) == len(positions)
	return sorted(db.roles, key=lambda rid: -db.roles[rid]["position"])


def _summary(db):
	return [(log["operation"], log["system"], log["target_type"], log["target_id"], log["action"]) for log in db.audit_logs]


# --- 認可・入力 ---

def test_self_create_is_member_scoped():
	dependency = inspect.signature(roles_api.self_create_role).parameters["_principal"].default.dependency
	assert dependency is require_member


@pytest.mark.parametrize("kwargs", [
	{"name": ""},
	{"name": "   "},
	{"name": "x" * 101},
	{"color": "blue"},
	{"color": "#12345"},
	{"category_id": ""},
])
def test_invalid_payload_is_rejected(kwargs):
	with pytest.raises(ValidationError):
		_payload(**kwargs)


def test_payload_does_not_accept_permissions():
	payload = _payload(permissions=8, hoist=True)
	assert not hasattr(payload, "permissions")
	assert _payload(name="  Splatoon  ").name == "Splatoon"


@pytest.mark.asyncio
async def test_missing_discord_id_is_rejected(db):
	discord = _Discord()
	with pytest.raises(HTTPException) as exc_info:
		await _self_create(db, discord, principal={"sub": "sub-1", "app_role": "member"})
	assert exc_info.value.status_code == 400
	discord.create.assert_not_called()


@pytest.mark.parametrize("category_id", ["cat-info", "cat-grade", "cat-unknown"])
@pytest.mark.asyncio
async def test_restricted_or_unknown_category_is_rejected(db, category_id):
	discord = _Discord()
	with pytest.raises(HTTPException) as exc_info:
		await _self_create(db, discord, _payload(category_id=category_id))
	assert exc_info.value.status_code == 403
	discord.create.assert_not_called()
	assert NEW_ROLE_ID not in db.roles


@pytest.mark.asyncio
async def test_category_without_restricted_flag_is_rejected(db):
	# フラグが欠けたカテゴリは拒否側に倒す
	del db.categories["cat-game"]["is_restricted"]
	discord = _Discord()
	with pytest.raises(HTTPException) as exc_info:
		await _self_create(db, discord)
	assert exc_info.value.status_code == 403
	discord.create.assert_not_called()


@pytest.mark.parametrize("name", ["Minecraft", " minecraft ", "MINECRAFT"])
@pytest.mark.asyncio
async def test_duplicate_name_is_rejected(db, name):
	discord = _Discord()
	with pytest.raises(HTTPException) as exc_info:
		await _self_create(db, discord, _payload(name=name))
	assert exc_info.value.status_code == 409
	discord.create.assert_not_called()


@pytest.mark.parametrize("name", [
	"administrator", "Administrator", "ADMINISTRATOR", " 管理者 ",
	"member", "会員", "OBOG", "OB/OG", "ob-og", "pre-member", "sub垢",
])
@pytest.mark.asyncio
async def test_reserved_role_name_is_rejected(db, name):
	# 会員種別と紛らわしい名前（予約名）のロールは作らせない
	discord = _Discord()
	with pytest.raises(HTTPException) as exc_info:
		await _self_create(db, discord, _payload(name=name))
	assert exc_info.value.status_code == 409
	discord.create.assert_not_called()
	assert NEW_ROLE_ID not in db.roles


def test_reserved_names_cover_all_membership_role_names():
	# 会員種別の判定はロール ID で行う（#234）が、会員種別の名前はすべて作成を拒否する
	names = {name for names in MEMBERSHIP_ROLE_NAMES.values() for name in names}

	assert {normalize_role_name(name) for name in names} <= roles_api._RESERVED_ROLE_NAME_KEYS


# --- 正常系 ---

@pytest.mark.asyncio
async def test_creates_role_without_permissions_and_assigns_creator(db):
	discord = _Discord()

	result = await _self_create(db, discord)

	sent = discord.create.call_args.args[2]
	assert sent["permissions"] == "0"
	assert (sent["hoist"], sent["mentionable"]) == (False, True)
	assert result["ok"] is True
	assert result["assigned"] is True
	assert result["role"]["role_id"] == NEW_ROLE_ID
	saved = db.roles[NEW_ROLE_ID]
	assert (saved["name"], saved["color"], saved["permissions"], saved["category_id"]) == ("Splatoon", "#3498DB", 0, "cat-game")
	# カテゴリの末尾（11 のすぐ下）に入り、別カテゴリの 12 より上になる
	assert _db_order(db) == ["11", NEW_ROLE_ID, "12"]
	assert result["role"]["position"] == saved["position"] == 3
	discord.add.assert_awaited_once_with(roles_api.DISCORD_GUILD_ID, "500", NEW_ROLE_ID, "token")
	assert db.members_of(NEW_ROLE_ID) == {"500"}
	assert _summary(db) == [
		("self_create", "discord", "role", NEW_ROLE_ID, "create"),
		("self_create", "db", "role", "11", "update"),
		("self_create", "db", "role", NEW_ROLE_ID, "create"),
		("self_create", "discord", "role", NEW_ROLE_ID, "reorder"),
		("self_create", "discord", "member_roles", "500", "update"),
		("self_create", "db", "member_roles", "500", "update"),
	]


@pytest.mark.asyncio
async def test_created_role_can_be_self_assigned_by_other_member(db):
	await _self_create(db)

	discord_roles = [
		{"role_id": "11", "position": 3, "managed": False},
		{"role_id": "12", "position": 2, "managed": False},
		{"role_id": NEW_ROLE_ID, "position": 1, "managed": False},
		{"role_id": "role-bot", "position": 10, "managed": True},
	]
	with patch.object(roles_api, "_get_token", return_value="token"), \
		patch.object(roles_api, "fetch_manifest", side_effect=lambda: _manifest(db)), \
		patch.object(roles_api, "fetch_guild_roles", new_callable=AsyncMock, return_value=discord_roles), \
		patch.object(roles_api, "fetch_guild_member", new_callable=AsyncMock, return_value={"role_ids": []}), \
		patch.object(roles_api, "fetch_bot_guild_member", new_callable=AsyncMock, return_value={"role_ids": ["role-bot"]}), \
		patch.object(roles_api, "fetch_role_ids_with_channel_permissions", new_callable=AsyncMock, return_value=set()), \
		patch.object(roles_api, "set_member_roles", new_callable=AsyncMock):
		result = await roles_api.self_batch_roles(
			roles_api.SelfBatchPayload(roles_to_add=[NEW_ROLE_ID]),
			OTHER_MEMBER,
			audit=AuditContext("req-2", "sub-2", "600"),
		)

	assert result["added"] == [NEW_ROLE_ID]
	assert db.members_of(NEW_ROLE_ID) == {"500", "600"}


# --- 失敗時 ---

@pytest.mark.asyncio
async def test_discord_create_failure_returns_502_and_saves_nothing(db):
	discord = _Discord(create_error=Exception("boom"))
	with pytest.raises(HTTPException) as exc_info:
		await _self_create(db, discord)
	assert exc_info.value.status_code == 502
	assert NEW_ROLE_ID not in db.roles
	discord.add.assert_not_called()


@pytest.mark.asyncio
async def test_db_failure_deletes_discord_role(db):
	db.fail_audit_insert = True
	discord = _Discord()

	with pytest.raises(HTTPException) as exc_info:
		await _self_create(db, discord)

	assert exc_info.value.status_code == 500
	assert "deleted" in exc_info.value.detail
	discord.delete.assert_awaited_once_with(roles_api.DISCORD_GUILD_ID, NEW_ROLE_ID, "token")
	assert NEW_ROLE_ID not in db.roles
	discord.add.assert_not_called()


@pytest.mark.asyncio
async def test_db_failure_reports_inconsistency_when_compensation_fails(db):
	db.fail_audit_insert = True
	discord = _Discord()
	discord.delete.side_effect = Exception("boom")

	with pytest.raises(HTTPException) as exc_info:
		await _self_create(db, discord)

	assert exc_info.value.status_code == 500
	assert "inconsistent" in exc_info.value.detail


@pytest.mark.asyncio
async def test_concurrent_duplicate_name_deletes_discord_role(db):
	discord = _Discord()

	# 検証のあと、保存までの間に同名のロールが作られた
	def add_duplicate(guild_id, token, payload):
		db.add_role("13", "splatoon", category_id="cat-game")
		return _created(payload)

	discord.create.side_effect = add_duplicate
	with pytest.raises(HTTPException) as exc_info:
		await _self_create(db, discord)

	assert exc_info.value.status_code == 409
	discord.delete.assert_awaited_once()
	assert NEW_ROLE_ID not in db.roles


@pytest.mark.asyncio
async def test_assign_failure_keeps_role(db):
	discord = _Discord(add_error=Exception("boom"))

	result = await _self_create(db, discord)

	assert result["ok"] is True
	assert result["assigned"] is False
	assert NEW_ROLE_ID in db.roles
	assert db.members_of(NEW_ROLE_ID) == set()
	discord.delete.assert_not_called()


@pytest.mark.asyncio
async def test_assignment_db_failure_reverts_discord_assignment(db, monkeypatch):
	def fail(*args, **kwargs):
		raise RuntimeError("db down")

	monkeypatch.setattr(roles_api, "batch_update_user_roles", fail)
	discord = _Discord()

	result = await _self_create(db, discord)

	assert result["assigned"] is False
	assert NEW_ROLE_ID in db.roles
	discord.remove.assert_awaited_once_with(roles_api.DISCORD_GUILD_ID, "500", NEW_ROLE_ID, "token")


@pytest.mark.asyncio
async def test_rate_limit(db):
	for _ in range(ROLE_SELF_CREATE_RATE_LIMIT):
		with pytest.raises(HTTPException) as exc_info:
			await _self_create(db, payload=_payload(category_id="cat-info"))
		assert exc_info.value.status_code == 403

	with pytest.raises(HTTPException) as exc_info:
		await _self_create(db)
	assert exc_info.value.status_code == 429


# --- 作成位置（規則は frontend の rolePosition.ts と同じ） ---

def _set_roles(db: FakeRoleDB, *roles: tuple) -> None:
	"""(role_id, category_id) を上から順に受け取り、マニフェストのロールを置き換える"""
	db.roles.clear()
	for i, (role_id, category_id) in enumerate(roles):
		db.add_role(role_id, f"name-{role_id}", category_id=category_id, position=len(roles) - i, is_our_bot=role_id == "bot")


def _insert(db: FakeRoleDB, category_id: str, locked_role_ids=None) -> tuple[dict, list[str]]:
	role = {"role_id": NEW_ROLE_ID, "name": "Splatoon", "color": "#3498DB", "permissions": 0, "category_id": category_id}
	return manifest_repository.insert_member_created_role(role, _audit(), locked_role_ids=locked_role_ids)


@pytest.fixture
def ordered_categories(db):
	for i, category_id in enumerate(["cat-game", "cat-skill", "cat-info", "cat-grade"]):
		db.categories[category_id]["display_order"] = i
	return db


@pytest.mark.parametrize(("roles", "category_id", "expected"), [
	# カテゴリの末尾
	([("bot", None), ("1", "cat-game"), ("2", "cat-game"), ("3", "cat-skill")], "cat-game", ["bot", "1", "2", "900", "3"]),
	# カテゴリのロールが離れているときは、最も下のロールのすぐ下
	([("bot", None), ("1", "cat-game"), ("3", "cat-skill"), ("2", "cat-game"), ("4", None)], "cat-game", ["bot", "1", "3", "2", "900", "4"]),
	# 空のカテゴリは、ロールのある直前のカテゴリの末尾
	([("bot", None), ("1", "cat-game"), ("4", "cat-grade")], "cat-skill", ["bot", "1", "900", "4"]),
	# 直前にもなければ、ロールのある直後のカテゴリの先頭
	([("bot", None), ("5", None), ("3", "cat-skill"), ("4", "cat-grade")], "cat-game", ["bot", "5", "900", "3", "4"]),
	# どのカテゴリにもロールがなければ最下位
	([("bot", None), ("5", None)], "cat-game", ["bot", "5", "900"]),
	# カテゴリのロールがすべて Bot より上にあるときは、Bot のすぐ下
	([("1", "cat-game"), ("6", None), ("bot", None), ("5", None)], "cat-game", ["1", "6", "bot", "900", "5"]),
	([], "cat-game", ["900"]),
])
def test_new_role_is_placed_by_category(ordered_categories, roles, category_id, expected):
	db = ordered_categories
	_set_roles(db, *roles)

	_, above = _insert(db, category_id)

	assert _db_order(db) == expected
	assert above == list(reversed(expected[:expected.index(NEW_ROLE_ID)]))


@pytest.mark.parametrize(("roles", "locked", "expected"), [
	# Bot が統合ロール（bot）より上のロール（tool）を持つときは、tool が基準になる
	(
		[("tool", None), ("1", "cat-game"), ("2", "cat-game"), ("bot", None)], {"tool"},
		["tool", "1", "2", "900", "bot"],
	),
	([("1", "cat-game"), ("tool", None), ("bot", None), ("5", None)], {"1", "tool"}, ["1", "tool", "900", "bot", "5"]),
	([("1", "cat-game"), ("tool", None)], {"1", "tool"}, ["1", "tool", "900"]),
	# Discord で削除されたロール（old）が上に残っていても、Bot より上には入れない
	(
		[("old", None), ("1", "cat-game"), ("bot", None), ("5", None)], {"1", "bot"},
		["old", "1", "bot", "900", "5"],
	),
])
def test_new_role_is_placed_below_top_role_of_bot(ordered_categories, roles, locked, expected):
	"""画面の rolePosition.test.mjs と同じ例・同じ結果にする（#213）"""
	db = ordered_categories
	_set_roles(db, *roles)

	_insert(db, "cat-game", frozenset(locked))

	assert _db_order(db) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(("bot_member", "expected"), [
	({"role_ids": ["role-bot", "role-tool"]}, ["role-tool", "11", NEW_ROLE_ID, "role-bot", "12"]),
	# Bot の最上位ロールを特定できないときは、統合ロールより上に入れない
	(None, ["role-tool", "11", "role-bot", NEW_ROLE_ID, "12"]),
])
async def test_self_create_uses_top_role_of_bot(db, bot_member, expected):
	db.add_role("role-tool", "Bot 管理用", position=9)
	db.add_role("role-bot", "Digitart", position=3, is_our_bot=True)
	db.roles["11"]["position"] = 4
	discord = _Discord(roles=_discord_roles(NEW_ROLE_ID, "12", "role-bot", "11", "role-tool"))
	discord.fetch_bot.return_value = bot_member

	await _self_create(db, discord)

	assert _db_order(db) == expected


def test_only_roles_above_new_role_are_shifted(ordered_categories):
	db = ordered_categories
	_set_roles(db, ("bot", None), ("1", "cat-game"), ("3", "cat-skill"), ("4", None))

	_insert(db, "cat-game")

	assert {rid: r["position"] for rid, r in db.roles.items()} == {"4": 1, "3": 2, NEW_ROLE_ID: 3, "1": 4, "bot": 5}
	assert {log["target_id"]: log["action"] for log in db.audit_logs} == {"1": "update", "bot": "update", NEW_ROLE_ID: "create"}


def test_duplicate_positions_are_separated_in_displayed_order(ordered_categories):
	# 以前の実装では、最下位のロールが同じ position になることがあった。画面には名前順に並ぶ
	db = ordered_categories
	_set_roles(db, ("bot", None), ("1", "cat-game"), ("2", "cat-game"), ("3", "cat-skill"))
	for role_id in ("1", "2", "3"):
		db.roles[role_id]["position"] = 1

	_insert(db, "cat-game")

	assert _db_order(db) == ["bot", "1", "2", NEW_ROLE_ID, "3"]


# --- Discord の並び替え ---

@pytest.mark.asyncio
async def test_moves_discord_role_sending_only_roles_up_to_destination(db):
	discord = _Discord(roles=_discord_roles(NEW_ROLE_ID, "12", "11", "role-bot", "admin"))

	await _self_create(db, discord)

	# 11・Bot・Bot より上のロールは送らない
	discord.reorder.assert_awaited_once_with(
		roles_api.DISCORD_GUILD_ID, "token", [{"id": "12", "position": 1}, {"id": NEW_ROLE_ID, "position": 2}],
	)
	log = next(log for log in db.audit_logs if log["action"] == "reorder")
	assert (log["before"], log["after"]) == ({"position": 1}, {"position": 2})


@pytest.mark.parametrize(("roles", "above", "expected"), [
	# すでに正しい位置にある
	(_discord_roles(NEW_ROLE_ID, "11", "role-bot"), ["11"], []),
	# 直上のロールが Discord にないときは、その次に近いロールのすぐ下
	(_discord_roles(NEW_ROLE_ID, "12", "11", "role-bot"), ["missing", "11"], [("12", 1), (NEW_ROLE_ID, 2)]),
	# 上にあるロールが Discord に1つもない
	(_discord_roles(NEW_ROLE_ID, "12", "role-bot"), ["missing"], []),
	# 直上のロールが Bot より上にあるときは、Bot のすぐ下
	(_discord_roles(NEW_ROLE_ID, "12", "role-bot", "11"), ["11"], [("12", 1), (NEW_ROLE_ID, 2)]),
	# Discord で Bot より上に動かされたロール（13）が直上にあっても、Bot より下で最も近いロールのすぐ下
	(_discord_roles(NEW_ROLE_ID, "14", "12", "11", "role-bot", "13"), ["13", "12", "11", "role-bot"], [("14", 1), (NEW_ROLE_ID, 2)]),
	# 作成したロールが一覧にない
	(_discord_roles("12", "11", "role-bot"), ["11"], []),
	# 最下位と position が同じ（ID の大きいほうが下）。直上のロールと重なる分だけ上へずらす
	(
		[{"role_id": NEW_ROLE_ID, "position": 1}, {"role_id": "12", "position": 1}, {"role_id": "11", "position": 2}, {"role_id": "role-bot", "position": 9}],
		["11"],
		[(NEW_ROLE_ID, 2), ("11", 3)],
	),
	# 重なりを解消すると Bot の位置に達する場合は動かさない
	(
		[{"role_id": NEW_ROLE_ID, "position": 1}, {"role_id": "12", "position": 1}, {"role_id": "11", "position": 2}, {"role_id": "role-bot", "position": 3}],
		["11"],
		[],
	),
])
def test_created_role_positions(roles, above, expected):
	bot_position = next(r["position"] for r in roles if r["role_id"] == "role-bot")

	payload = roles_api._created_role_positions(NEW_ROLE_ID, above, roles, bot_position)

	assert [(p["id"], p["position"]) for p in payload] == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("failing", ["fetch_roles", "fetch_bot", "reorder"])
async def test_move_failure_keeps_role_and_assigns_creator(db, failing):
	discord = _Discord()
	getattr(discord, failing).side_effect = Exception("boom")

	result = await _self_create(db, discord)

	assert result["ok"] is True
	assert result["assigned"] is True
	assert _db_order(db) == ["11", NEW_ROLE_ID, "12"]
	discord.delete.assert_not_called()
	assert "reorder" not in [log["action"] for log in db.audit_logs]


@pytest.mark.asyncio
async def test_does_not_move_when_bot_role_is_unknown(db):
	discord = _Discord()
	discord.fetch_bot.return_value = None

	result = await _self_create(db, discord)

	assert result["assigned"] is True
	discord.reorder.assert_not_called()
