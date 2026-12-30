"""Discord で直接削除されたロールを push で作り直すときのテスト（#322）

- 作り直したロールの ID で DB を更新し、同じ push で並び替え・割り当ての対象にする
- 続けて push しても、作成・削除を繰り返さない
- 会員種別のロール（環境変数で ID を指定するもの）は作り直さず、errors に入れ、種別を missing_membership_types で返す（#377）
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from app.api.v1 import roles as roles_api
from app.db import audit_repository, guild_repository, manifest_repository, push_baseline_repository
from app.db.audit_repository import AuditContext
from tests.fake_role_db import FakeRoleDB

GUILD_ID = "1000"
AUDIT = AuditContext("req-push", "sub-1", "111", "push")
BOT_ROLE_ID = "50"
MEMBERSHIP_ENV = {
	"ADMIN_ROLE_IDS": "61", "MEMBER_ROLE_IDS": "62", "OBOG_ROLE_IDS": "63",
	"SUB_USER_ROLE_IDS": "64", "PRE_MEMBER_ROLE_ID": "65",
}


class FakeDiscord:
	"""ロールとメンバーのロールだけを持つ Discord の代わり。"""

	def __init__(self):
		self.roles: dict[str, dict] = {}
		self.member_roles: dict[str, set[str]] = {}
		self.created: list[str] = []
		self.deleted: list[str] = []
		self.sent_order: list[str] = []

	def add_role(self, role_id: str, position: int, **kwargs) -> None:
		self.roles[role_id] = {
			"role_id": role_id, "name": "role", "color": "#000000", "hoist": False, "mentionable": False,
			"permissions": 0, "position": position, "managed": False, "is_our_bot": False, **kwargs,
		}

	async def fetch_roles(self, *args, **kwargs):
		return [dict(role) for role in self.roles.values()]

	async def fetch_members(self, *args, **kwargs):
		return [{"user_id": user_id, "role_ids": sorted(ids)} for user_id, ids in self.member_roles.items()]

	async def create(self, guild_id, token, payload, **kwargs):
		role_id = str(900 + len(self.created))
		self.add_role(role_id, 1, name=payload["name"])
		self.created.append(role_id)
		return dict(self.roles[role_id])

	async def delete(self, guild_id, role_id, token, **kwargs):
		del self.roles[role_id]
		self.deleted.append(role_id)

	async def reorder(self, guild_id, token, payload):
		self.sent_order = [p["id"] for p in payload]

	async def add_member_role(self, guild_id, user_id, role_id, token, **kwargs):
		self.member_roles[user_id].add(role_id)


@pytest.fixture
def db(monkeypatch):
	for name, value in MEMBERSHIP_ENV.items():
		monkeypatch.setenv(name, value)
	fake = FakeRoleDB()
	for module in (audit_repository, manifest_repository, guild_repository, push_baseline_repository):
		monkeypatch.setattr(module, "_connect", fake.connect)
	fake.add_category("cat-game", "ゲーム")
	fake.add_role(BOT_ROLE_ID, "bot", position=10, is_our_bot=True)
	fake.add_role("11", "deleted-role", position=2, category_id="cat-game")
	fake.add_role("12", "kept-role", position=1, category_id="cat-game")
	fake.assign("11", "500")
	return fake


@pytest.fixture
def discord():
	"""ロール 11 が直接削除された後の Discord。"""
	fake = FakeDiscord()
	fake.add_role(GUILD_ID, 0)
	fake.add_role("12", 1, name="kept-role")
	fake.add_role(BOT_ROLE_ID, 10, name="bot", managed=True)
	fake.member_roles = {"500": set()}
	return fake


async def _push(db: FakeRoleDB, discord: FakeDiscord):
	def _manifest():
		return {"categories": [dict(c) for c in db.categories.values()], "roles": [dict(r) for r in db.roles.values()]}

	def _assignments_for_user(user_id):
		return {role_id: [user] for role_id, user in db.assignments if user == user_id}

	notify = AsyncMock()
	with patch.object(roles_api, "_get_token", return_value="token"), \
		patch.object(roles_api, "DISCORD_GUILD_ID", GUILD_ID), \
		patch.object(roles_api, "fetch_manifest", side_effect=_manifest), \
		patch.object(roles_api, "fetch_role_assignments", side_effect=lambda: {r: sorted(db.members_of(r)) for r, _ in db.assignments}), \
		patch.object(roles_api, "fetch_role_assignments_for_user", side_effect=_assignments_for_user), \
		patch.object(roles_api, "fetch_guild_roles", new=discord.fetch_roles), \
		patch.object(roles_api, "fetch_all_guild_members", new=discord.fetch_members), \
		patch.object(roles_api, "fetch_bot_guild_member", new=AsyncMock(return_value={"role_ids": [BOT_ROLE_ID]})), \
		patch.object(roles_api, "create_guild_role", new=discord.create), \
		patch.object(roles_api, "delete_guild_role", new=discord.delete), \
		patch.object(roles_api, "edit_guild_role", new=AsyncMock()), \
		patch.object(roles_api, "reorder_guild_roles", new=discord.reorder), \
		patch.object(roles_api, "add_role_to_member", new=discord.add_member_role), \
		patch.object(roles_api, "notify_roles_created", new=notify), \
		patch.object(roles_api, "_notify_bot_to_reconcile", new=AsyncMock(return_value=True)):
		result = await roles_api.push_roles_to_discord({}, AUDIT)
	return result, notify


@pytest.mark.asyncio
async def test_recreated_role_is_restored_in_one_push(db, discord):
	result, notify = await _push(db, discord)

	assert (result["ok"], result["created"], result["deleted"], result["assigned_adds"]) == (True, 1, 0, 1)
	# DB の定義と割り当ての ID が、作り直したロールの ID に置き換わる
	assert set(db.roles) == {BOT_ROLE_ID, "12", "900"}
	assert db.assignments == {("900", "500")}
	# 並び替えと割り当ての反映の対象になる
	assert discord.sent_order == ["12", "900", BOT_ROLE_ID]
	assert discord.member_roles["500"] == {"900"}
	# 新規ロールではないため、作成の通知はしない
	assert notify.await_args.args[0] == []
	# 会員種別ではないロールは、消えていても対象にしない（#377）
	assert result["missing_membership_types"] == []


@pytest.mark.asyncio
async def test_second_push_does_not_recreate_role(db, discord):
	await _push(db, discord)
	logs_after_first = len(db.audit_logs)

	result, _ = await _push(db, discord)

	assert (result["ok"], result["created"], result["deleted"]) == (True, 0, 0)
	assert discord.created == ["900"]
	assert discord.deleted == []
	assert [log["action"] for log in db.audit_logs[logs_after_first:] if log["action"] in ("create", "delete", "rename_id")] == []


@pytest.mark.asyncio
async def test_recreation_is_audited_with_same_request_id(db, discord):
	await _push(db, discord)

	logs = {(log["system"], log["action"]): log for log in db.audit_logs if log["target_type"] == "role"}
	assert logs[("discord", "create")]["target_id"] == "900"
	assert logs[("db", "rename_id")]["before"] == {"role_id": "11"}
	assert logs[("db", "rename_id")]["after"] == {"role_id": "900"}
	assert {log["request_id"] for log in db.audit_logs} == {"req-push"}


@pytest.mark.asyncio
async def test_new_draft_role_is_still_notified(db, discord):
	db.add_role("draft-a", "new-role", position=3, category_id="cat-game")

	_, notify = await _push(db, discord)

	draft_id = next(role_id for role_id, role in db.roles.items() if role["name"] == "new-role")
	assert notify.await_args.args[0] == [draft_id]


@pytest.mark.parametrize(("role_id", "membership_type"), [
	("61", "admin"), ("62", "member"), ("63", "obog"), ("64", "sub_user"), ("65", "pre_member"),
])
@pytest.mark.asyncio
async def test_missing_membership_role_is_not_recreated(db, discord, role_id, membership_type):
	del db.roles["11"]
	db.assignments.clear()
	db.add_role(role_id, "membership-role", position=3)
	db.assign(role_id, "500")

	for _ in range(2):
		result, _ = await _push(db, discord)

		assert result["ok"] is False
		assert result["errors"] == [f"Failed to create role {role_id} ({roles_api.PUSH_ERROR_MEMBERSHIP_ROLE_MISSING})"]
		assert result["missing_membership_types"] == [membership_type]

	assert discord.created == []
	assert discord.deleted == []
	assert role_id in db.roles
	assert db.assignments == {(role_id, "500")}


@pytest.mark.asyncio
async def test_missing_membership_types_are_listed_once_per_type(db, discord, monkeypatch):
	# 1 つの種別に複数のロールを設定できるため、種別は重複させない（#377）
	monkeypatch.setenv("MEMBER_ROLE_IDS", "62,66")
	for role_id in ("62", "66", "65"):
		db.add_role(role_id, "membership-role", position=3)

	result, _ = await _push(db, discord)

	assert len(result["errors"]) == 3
	assert result["missing_membership_types"] == ["member", "pre_member"]


@pytest.mark.asyncio
async def test_membership_role_in_discord_is_not_reported_as_missing(db, discord):
	db.add_role("62", "membership-role", position=3)
	discord.add_role("62", 3, name="membership-role")

	result, _ = await _push(db, discord)

	assert result["ok"] is True
	assert result["missing_membership_types"] == []
