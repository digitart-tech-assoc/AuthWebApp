"""サブアカウントの登録のテスト（#345）"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import sub_accounts as api
from app.core.auth import get_current_principal
from app.db import sub_account_repository
from app.services import discord_client, sub_account_discord
from tests.fake_role_db import FakeRoleDB

OWNER, SUB, TOKEN = "100", "900", "invite-token"
SUB_ROLE, PRE_ROLE = "role-sub", "role-pre"
ACCEPT, PREVIEW = "/api/v1/sub-accounts/invites/accept", "/api/v1/sub-accounts/invites/preview"


@pytest.fixture
def db(monkeypatch):
	monkeypatch.setenv("SUB_USER_ROLE_IDS", SUB_ROLE)
	monkeypatch.setenv("PRE_MEMBER_ROLE_ID", PRE_ROLE)
	fake = FakeRoleDB()
	monkeypatch.setattr(sub_account_repository, "_connect", fake.connect)
	fake.add_membership(OWNER, "member")
	fake.invites[api._hash_token(TOKEN)] = {
		"issuer_discord_id": OWNER, "expires_at": datetime.now(timezone.utc) + timedelta(minutes=5),
		"used_at": None, "used_by_discord_id": None,
	}
	return fake


@pytest.fixture
def discord(monkeypatch):
	"""Discord の呼び出しを差し替える。member に None 以外を入れるとサーバーに参加済みになる"""
	monkeypatch.setenv("DISCORD_TOKEN", "token")
	monkeypatch.setenv("DISCORD_GUILD_ID", "1")
	monkeypatch.setenv("DISCORD_INVITE_CHANNEL_ID", "2")

	class Discord:
		fetch = AsyncMock(return_value=None)
		invite = AsyncMock(return_value={"code": "abc"})
		add = AsyncMock()
		remove = AsyncMock()
		audit = AsyncMock()

	monkeypatch.setattr(sub_account_discord, "fetch_guild_member", Discord.fetch)
	monkeypatch.setattr(api, "fetch_guild_member", Discord.fetch)
	monkeypatch.setattr(discord_client, "create_channel_invite", Discord.invite)
	monkeypatch.setattr(sub_account_discord, "add_role_to_member", Discord.add)
	monkeypatch.setattr(sub_account_discord, "remove_role_from_member", Discord.remove)
	monkeypatch.setattr(sub_account_discord, "record_discord_audit_safely", Discord.audit)
	return Discord


@pytest.fixture
def client(db, discord):
	_login(SUB)
	yield TestClient(main.app)
	main.app.dependency_overrides.clear()


def _login(discord_id):
	main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "discord_id": discord_id, "app_role": "none"}


def _post(client, url=ACCEPT, token=TOKEN):
	return client.post(url, json={"token": token})


def test_register_new_account(client, db, discord, caplog):
	res = _post(client)

	assert (res.status_code, res.json()) == (200, {
		"registered": True, "in_server": False, "roles_synced": False, "discord_invite_url": "https://discord.gg/abc",
	})
	assert db.memberships[(SUB, "sub_user")] == OWNER
	assert db.owners == {SUB: OWNER}
	assert db.members_of(SUB_ROLE) == {SUB}
	invite = db.invites[api._hash_token(TOKEN)]
	assert invite["used_at"] is not None and invite["used_by_discord_id"] == SUB
	assert [(log["operation"], log["target_type"], log["after"]) for log in db.audit_logs] == [
		("sub_account_register", "membership", {"added": ["sub_user"], "removed": [], "owner_discord_id": OWNER}),
		("sub_account_register", "member_roles", {"added": [SUB_ROLE], "removed": []}),
	]
	assert db.advisory_locks == ["membership"]
	assert discord.invite.call_args.kwargs["max_uses"] == 1
	assert TOKEN not in caplog.text and TOKEN not in str(db.audit_logs)


def test_register_pre_member_in_server(client, db, discord):
	db.add_membership(SUB, "pre_member")
	db.assign(PRE_ROLE, SUB)
	discord.fetch.return_value = {"role_ids": [PRE_ROLE, "other"]}

	body = _post(client).json()

	assert (body["in_server"], body["roles_synced"], body["discord_invite_url"]) == (True, True, None)
	assert db.membership_types_of(SUB) == {"sub_user"}
	assert db.members_of(PRE_ROLE) == set()
	discord.add.assert_awaited_once_with("1", SUB, SUB_ROLE, "token")
	discord.remove.assert_awaited_once_with("1", SUB, PRE_ROLE, "token")
	assert discord.audit.call_args.args[1][0].after == {"added": [SUB_ROLE], "removed": [PRE_ROLE]}


def test_discord_failure_keeps_registration(client, db, discord, caplog):
	discord.fetch.side_effect = RuntimeError("secret")
	assert _post(client).json() == {"registered": True, "in_server": None, "roles_synced": False, "discord_invite_url": None}
	assert db.membership_types_of(SUB) == {"sub_user"}

	# 同じ人がやり直すと、登録は変えずに Discord の処理だけをやり直す
	logs = len(db.audit_logs)
	discord.fetch.side_effect = None
	discord.fetch.return_value = {"role_ids": []}
	discord.add.side_effect = RuntimeError("secret")
	body = _post(client).json()
	assert (body["in_server"], body["roles_synced"]) == (True, False)
	assert len(db.audit_logs) == logs
	assert "secret" not in caplog.text


def _used(db):
	db.invites[api._hash_token(TOKEN)].update(used_at=datetime.now(timezone.utc), used_by_discord_id="901")


def _expired(db):
	db.invites[api._hash_token(TOKEN)]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)


def _issuer_left(db):
	db.memberships.clear()


REJECTED = [
	(lambda db: db.invites.clear(), 404, "invite_not_found"),
	(_used, 409, "invite_used"),
	(_expired, 410, "invite_expired"),
	(lambda db: _login(OWNER), 409, "self_invite"),
	(lambda db: db.add_membership(SUB, "member"), 409, "already_member"),
	(lambda db: db.add_membership(SUB, "obog"), 409, "already_member"),
	(lambda db: db.add_membership(SUB, "admin"), 409, "already_member"),
	(lambda db: db.add_membership(SUB, "sub_user"), 409, "already_sub_account"),
	(lambda db: db.paid_invitations.add(SUB), 409, "has_member_records"),
	(lambda db: db.student_profiles.update({SUB: "profile-1"}), 409, "has_member_records"),
	(_issuer_left, 403, "issuer_not_eligible"),
	(lambda db: db.add_membership("902", "sub_user", owner=OWNER), 409, "limit_reached"),
]


@pytest.mark.parametrize("url", [ACCEPT, PREVIEW])
@pytest.mark.parametrize(("arrange", "status", "code"), REJECTED)
def test_rejected(client, db, discord, url, arrange, status, code):
	arrange(db)
	before = (dict(db.memberships), dict(db.owners), str(db.invites))

	res = _post(client, url)

	assert (res.status_code, res.json()["detail"]["code"]) == (status, code)
	assert (dict(db.memberships), dict(db.owners), str(db.invites)) == before
	assert db.audit_logs == []
	discord.invite.assert_not_called()


@pytest.mark.parametrize("url", [ACCEPT, PREVIEW])
def test_rejected_when_role_is_not_configured(client, db, discord, monkeypatch, caplog, url):
	"""未設定のまま登録すると、pre-member だけが外れて sub垢 が付かない（#419）"""
	monkeypatch.setenv("SUB_USER_ROLE_IDS", "")
	db.add_membership(SUB, "pre_member")
	db.assign(PRE_ROLE, SUB)
	discord.fetch.return_value = {"role_ids": [PRE_ROLE]}

	res = _post(client, url)

	assert (res.status_code, res.json()["detail"]["code"]) == (503, "not_configured")
	assert db.membership_types_of(SUB) == {"pre_member"}
	assert db.members_of(PRE_ROLE) == {SUB}
	assert db.invites[api._hash_token(TOKEN)]["used_at"] is None
	assert db.audit_logs == []
	for call in (discord.fetch, discord.invite, discord.add, discord.remove):
		call.assert_not_called()
	assert "SUB_USER_ROLE_IDS" in caplog.text
	assert TOKEN not in caplog.text and SUB not in caplog.text

	# 設定した後は、同じ招待で登録できる
	monkeypatch.setenv("SUB_USER_ROLE_IDS", SUB_ROLE)
	assert _post(client).json()["roles_synced"] is True
	assert db.membership_types_of(SUB) == {"sub_user"}


def test_registered_account_removed_later_cannot_reuse_invite(client, db):
	_post(client)
	del db.memberships[(SUB, "sub_user")]
	db.owners.clear()

	assert _post(client).json()["detail"]["code"] == "invite_used"


def test_failed_audit_rolls_back(client, db):
	db.fail_audit_insert = True

	with pytest.raises(Exception):
		_post(client)

	assert db.membership_types_of(SUB) == set()
	assert db.invites[api._hash_token(TOKEN)]["used_at"] is None


def test_preview_does_not_change_anything(client, db, discord):
	discord.fetch.return_value = {"username": "sample", "display_name": "見本", "avatar": "a", "role_ids": []}

	body = _post(client, PREVIEW).json()

	assert body == {
		"issuer": {"username": "sample", "display_name": "見本"},
		"expires_at": db.invites[api._hash_token(TOKEN)]["expires_at"].isoformat(), "registered": False,
	}
	assert db.membership_types_of(SUB) == set()
	_post(client)
	assert _post(client, PREVIEW).json()["registered"] is True


def test_discord_account_is_required(client):
	_login(None)
	assert _post(client).status_code == 401
	assert _post(client, PREVIEW).status_code == 401
