"""POST /roles/members/sync での、Bot が操作できないロールの割当の同期のテスト（#239）

- Bot より上のロールと managed ロールの割当だけを、Discord に合わせる
- Bot が操作できるロールは DB を正とし、Discord と違っていても変えない
- 会員種別のロール（admin 以外）は user_memberships を正とし、Bot より上にあっても変えない
- Bot の最上位ロールが分からないときは割当に触れず、user_memberships の同期は続ける
"""
from __future__ import annotations

import logging
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from app.api.v1 import roles as roles_api
from app.db import membership_repository
from app.db.audit_repository import AuditContext
from tests.fake_role_db import FakeRoleDB

GUILD_ID = "1000"
ADMIN, BOT, MANAGED, MEMBER, PRE, GAME = "61", "50", "70", "62", "65", "11"
AUDIT = AuditContext(request_id="req-sync", actor_sub="sub-1", actor_discord_id="1")
PRINCIPAL = {"app_role": "admin", "discord_id": "1"}


def _role(role_id: str, position: int, managed: bool = False) -> dict:
	return {"role_id": role_id, "name": f"role-{role_id}", "position": position, "managed": managed}


# ADMIN は Bot より上、BOT は Bot 自身のロール、MANAGED は Bot より下にある連携サービスのロール
DISCORD_ROLES = [
	_role(GUILD_ID, 0), _role(GAME, 1), _role(PRE, 2), _role(MEMBER, 3), _role(MANAGED, 4, managed=True),
	_role(BOT, 5, managed=True), _role(ADMIN, 6),
]


@pytest.fixture
def db(monkeypatch):
	monkeypatch.setenv("ADMIN_ROLE_IDS", ADMIN)
	monkeypatch.setenv("MEMBER_ROLE_IDS", MEMBER)
	monkeypatch.setenv("PRE_MEMBER_ROLE_ID", PRE)
	monkeypatch.delenv("OBOG_ROLE_IDS", raising=False)
	monkeypatch.delenv("SUB_USER_ROLE_IDS", raising=False)
	fake = FakeRoleDB()
	monkeypatch.setattr(membership_repository, "_connect", fake.connect)
	for role_id in (GUILD_ID, ADMIN, BOT, MANAGED, MEMBER, PRE, GAME, "draft-a"):
		fake.add_role(role_id)
	return fake


async def _sync(members: dict[str, list[str]], *, bot_member=None, bot_error=None, roles=DISCORD_ROLES):
	guild_members = [
		{"user_id": user_id, "username": "u", "display_name": "u", "avatar": None, "role_ids": role_ids}
		for user_id, role_ids in members.items()
	]
	fetch_bot = AsyncMock(return_value=bot_member or {"role_ids": [BOT]}, side_effect=bot_error)
	with patch.object(roles_api, "_get_token", return_value="token"), \
		patch.object(roles_api, "DISCORD_GUILD_ID", GUILD_ID), \
		patch.object(roles_api, "fetch_guild_roles", new=AsyncMock(return_value=roles)), \
		patch.object(roles_api, "fetch_all_guild_members", new=AsyncMock(return_value=guild_members)), \
		patch.object(roles_api, "fetch_bot_guild_member", new=fetch_bot), \
		patch.object(roles_api, "save_guild_members"):
		return await roles_api.sync_members_from_discord(PRINCIPAL, audit=AUDIT)


@pytest.mark.asyncio
async def test_syncs_roles_above_bot_in_both_directions(db):
	# 2 は Discord で admin を外され、3 は付けられた。4 はサーバーを抜けた
	db.assign(ADMIN, "1", "2", "4")
	for user_id in ("1", "2", "4"):
		db.add_membership(user_id, "admin")

	result = await _sync({"1": [ADMIN], "2": [], "3": [ADMIN]})

	assert db.members_of(ADMIN) == {"1", "3"}
	assert {d for d, t in db.memberships if t == "admin"} == {"1", "3"}
	assert result["assignment_sync"] == {"role_ids": sorted([ADMIN, BOT, MANAGED]), "added": 1, "removed": 2}
	# 途中で失敗したときにまとめて戻ることは test_audit_failure_rolls_back_memberships_too で確かめる
	assert db.rollbacks == 0


@pytest.mark.asyncio
async def test_syncs_managed_role_below_bot(db):
	db.assign(MANAGED, "2")

	await _sync({"1": [MANAGED], "2": []})

	assert db.members_of(MANAGED) == {"1"}


@pytest.mark.asyncio
async def test_does_not_change_roles_bot_can_manage(db):
	# 保存した変更の push が失敗した状態で同期しても、DB の割当を Discord の状態で上書きしない
	db.assign(GAME, "2")
	db.assign(MEMBER, "2")

	result = await _sync({"1": [GAME, MEMBER], "2": []})

	assert db.members_of(GAME) == {"2"}
	assert db.members_of(MEMBER) == {"2"}
	assert not {GAME, MEMBER, PRE} & set(result["assignment_sync"]["role_ids"])


@pytest.mark.asyncio
async def test_does_not_change_membership_roles_above_bot(db, monkeypatch, caplog):
	# Bot のロールが会員種別のロールより下に移動した状態。user_memberships は Discord に合わせないため、割当も変えない
	obog, sub = "63", "64"
	monkeypatch.setenv("OBOG_ROLE_IDS", obog)
	monkeypatch.setenv("SUB_USER_ROLE_IDS", sub)
	types = {MEMBER: "member", PRE: "pre_member", obog: "obog", sub: "sub_user"}
	db.add_role(obog)
	db.add_role(sub)
	for i, (role_id, m_type) in enumerate(types.items()):
		db.assign(role_id, f"2{i}")
		db.add_membership(f"2{i}", m_type)
	db.assign(ADMIN, "2")
	memberships_before = {(d, t) for d, t in db.memberships}
	roles = [
		_role(GUILD_ID, 0), _role(GAME, 1), _role(BOT, 2, managed=True),
		*(_role(role_id, 3 + i) for i, role_id in enumerate(types)), _role(ADMIN, 9),
	]

	with caplog.at_level(logging.WARNING, logger=roles_api.logger.name):
		result = await _sync({"3": [*types], "1": [ADMIN]}, roles=roles)

	for i, role_id in enumerate(types):
		assert db.members_of(role_id) == {f"2{i}"}
	assert {(d, t) for d, t in db.memberships if t != "admin"} == memberships_before
	# admin は Discord を正とするため、今までどおり合わせる
	assert db.members_of(ADMIN) == {"1"}
	assert result["assignment_sync"]["role_ids"] == sorted([ADMIN, BOT])
	assert "skipped assignments of membership roles" in caplog.text


@pytest.mark.asyncio
async def test_does_not_warn_when_bot_can_manage_membership_roles(db, caplog):
	with caplog.at_level(logging.WARNING, logger=roles_api.logger.name):
		await _sync({"1": [ADMIN]})

	assert "skipped assignments of membership roles" not in caplog.text


@pytest.mark.asyncio
async def test_ignores_unregistered_everyone_and_draft_roles(db):
	del db.roles[MANAGED]
	db.assign("draft-a", "1")
	db.assign(GUILD_ID, "9")

	await _sync({"1": [MANAGED, GUILD_ID]})

	assert db.members_of(MANAGED) == set()
	assert db.members_of("draft-a") == {"1"}
	assert db.members_of(GUILD_ID) == {"9"}


@pytest.mark.parametrize("bot", [
	pytest.param({"bot_error": RuntimeError("secret detail")}, id="fetch-failed"),
	pytest.param({"bot_member": {"role_ids": ["unknown"]}}, id="unknown-role"),
])
@pytest.mark.asyncio
async def test_skips_assignments_when_bot_position_is_unknown(db, caplog, bot):
	db.assign(ADMIN, "2")
	db.assign(GAME, "2")
	db.add_membership("2", "admin")

	with caplog.at_level(logging.WARNING, logger=roles_api.logger.name):
		result = await _sync({"1": [ADMIN, GAME], "2": []}, **bot)

	assert db.members_of(ADMIN) == {"2"}
	assert db.members_of(GAME) == {"2"}
	assert result["assignment_sync"] is None
	assert "skipped role assignments" in caplog.text
	assert "secret detail" not in caplog.text
	# user_memberships の同期は続ける
	assert {d for d, t in db.memberships if t == "admin"} == {"1"}


@pytest.mark.asyncio
async def test_empty_guild_changes_nothing(db):
	db.assign(ADMIN, "2")
	db.add_membership("2", "admin")

	with pytest.raises(HTTPException) as error:
		await _sync({})

	assert error.value.status_code == 502
	assert db.members_of(ADMIN) == {"2"}
	assert db.membership_types_of("2") == {"admin"}


@pytest.mark.asyncio
async def test_records_only_actual_changes(db):
	db.assign(ADMIN, "1", "2")
	db.assign(BOT, "9")

	await _sync({"1": [ADMIN], "9": [BOT]})

	assert db.audit_logs == [{
		"request_id": "req-sync", "operation": "members_sync", "system": "db",
		"target_type": "role_assignment", "target_id": ADMIN, "action": "update",
		"before": None, "after": {"added": [], "removed": ["2"]},
		"actor_sub": "sub-1", "actor_discord_id": "1",
	}]


@pytest.mark.asyncio
async def test_audit_failure_rolls_back_memberships_too(db):
	db.assign(ADMIN, "2")
	db.add_membership("2", "admin")
	db.fail_audit_insert = True

	with pytest.raises(HTTPException):
		await _sync({"1": [ADMIN]})

	assert db.members_of(ADMIN) == {"2"}
	assert {d for d, t in db.memberships if t == "admin"} == {"2"}
