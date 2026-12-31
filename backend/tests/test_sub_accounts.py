"""サブアカウントの招待の発行と、紐づくサブアカウントの取得のテスト（#344）"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import sub_accounts as api
from app.core.auth import get_current_principal
from app.core.config import SUB_ACCOUNT_INVITE_RATE_LIMIT
from app.db import sub_account_repository
from tests.fake_role_db import FakeRoleDB

OWNER, SUB = "100", "900"


@pytest.fixture
def db(monkeypatch):
	monkeypatch.setenv("SUB_USER_ROLE_IDS", "role-sub")
	fake = FakeRoleDB()
	monkeypatch.setattr(sub_account_repository, "_connect", fake.connect)
	return fake


@pytest.fixture
def client():
	yield TestClient(main.app)
	main.app.dependency_overrides.clear()


def _login(discord_id=OWNER, app_role="member"):
	main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "discord_id": discord_id, "app_role": app_role}


# --- 発行 ---

@pytest.mark.parametrize("m_type", ["member", "obog"])
def test_invite_is_issued_and_only_hash_is_saved(client, db, caplog, m_type):
	_login(app_role=m_type)
	db.add_membership(OWNER, m_type)

	res = client.post("/api/v1/sub-accounts/invites")

	assert res.status_code == 200
	token = res.json()["token"]
	assert list(db.invites) == [api._hash_token(token)]
	assert token not in str(db.invites)
	assert token not in caplog.text
	invite = db.invites[api._hash_token(token)]
	assert (invite["issuer_discord_id"], invite["used_at"]) == (OWNER, None)
	assert datetime.fromisoformat(res.json()["expires_at"]) == invite["expires_at"]
	assert timedelta(minutes=29) < invite["expires_at"] - datetime.now(timezone.utc) <= timedelta(minutes=30)
	# 種別を変える経路と直列化する
	assert db.advisory_locks == ["membership"]


def test_new_invite_replaces_unused_one(client, db):
	_login()
	db.add_membership(OWNER, "member")
	db.invites["used"] = {"issuer_discord_id": OWNER, "used_at": datetime.now(timezone.utc)}
	db.invites["other"] = {"issuer_discord_id": "200", "used_at": None}

	first = client.post("/api/v1/sub-accounts/invites").json()["token"]
	second = client.post("/api/v1/sub-accounts/invites").json()["token"]

	assert first != second
	assert set(db.invites) == {"used", "other", api._hash_token(second)}


@pytest.mark.parametrize(("app_role", "types"), [("sub_user", ["sub_user"]), ("admin", ["admin"]), ("member", ["member", "sub_user"])])
def test_ineligible_member_cannot_issue(client, db, app_role, types):
	_login(app_role=app_role)
	for m_type in types:
		db.add_membership(OWNER, m_type)

	res = client.post("/api/v1/sub-accounts/invites")

	assert (res.status_code, res.json()["detail"]["code"]) == (403, "issuer_not_eligible")
	assert db.invites == {}


def test_pre_member_is_forbidden(client, db):
	_login(app_role="pre_member")
	assert client.post("/api/v1/sub-accounts/invites").status_code == 403
	assert client.get("/api/v1/sub-accounts").status_code == 403


def test_limit_is_enforced(client, db):
	_login()
	db.add_membership(OWNER, "member")
	db.add_membership(SUB, "sub_user", owner=OWNER)

	res = client.post("/api/v1/sub-accounts/invites")

	assert (res.status_code, res.json()["detail"]["code"]) == (409, "limit_reached")


@pytest.mark.parametrize("value", [None, "", " , "])
def test_issue_is_rejected_when_role_is_not_configured(client, db, monkeypatch, caplog, value):
	if value is None:
		monkeypatch.delenv("SUB_USER_ROLE_IDS")
	else:
		monkeypatch.setenv("SUB_USER_ROLE_IDS", value)
	_login()
	db.add_membership(OWNER, "member")
	db.invites["unused"] = {"issuer_discord_id": OWNER, "used_at": None}

	res = client.post("/api/v1/sub-accounts/invites")

	assert (res.status_code, res.json()["detail"]["code"]) == (503, "not_configured")
	assert set(db.invites) == {"unused"}
	assert "SUB_USER_ROLE_IDS" in caplog.text
	assert "SUB_USER_ROLE_IDS" not in res.text


def test_issue_is_rate_limited(client, db):
	_login()
	db.add_membership(OWNER, "member")
	statuses = [client.post("/api/v1/sub-accounts/invites").status_code for _ in range(SUB_ACCOUNT_INVITE_RATE_LIMIT + 1)]
	assert statuses == [200] * SUB_ACCOUNT_INVITE_RATE_LIMIT + [429]


# --- 一覧 ---

def _account(**kwargs):
	return {
		"discord_id": SUB, "registered_at": "2026-12-25T00:00:00+00:00",
		"username": None, "display_name": None, "avatar": None, **kwargs,
	}


@pytest.fixture
def listed(monkeypatch):
	"""一覧の DB の結果を差し替える（SQL は実際の PostgreSQL で確かめる）"""
	def _set(accounts, types=("member",), member=None):
		monkeypatch.setattr(sub_account_repository, "fetch_sub_accounts", lambda discord_id: accounts)
		monkeypatch.setattr(sub_account_repository, "fetch_membership_types", lambda discord_id: set(types))
		monkeypatch.setenv("DISCORD_TOKEN", "token")
		monkeypatch.setenv("DISCORD_GUILD_ID", "1")
		fetch = AsyncMock(side_effect=member if isinstance(member, Exception) else [member])
		monkeypatch.setattr(api, "fetch_guild_member", fetch)
		return fetch
	return _set


def test_list_uses_saved_profile(client, listed):
	_login()
	fetch = listed([_account(username="sample", display_name="見本")])

	assert client.get("/api/v1/sub-accounts").json() == {
		"sub_accounts": [_account(username="sample", display_name="見本")], "limit": 1, "eligible": True, "can_invite": False,
	}
	fetch.assert_not_called()


def test_list_falls_back_to_discord_profile(client, listed):
	_login()
	listed([_account()], member={"user_id": SUB, "username": "sample", "display_name": "見本", "avatar": None, "role_ids": []})

	assert client.get("/api/v1/sub-accounts").json()["sub_accounts"] == [_account(username="sample", display_name="見本")]


@pytest.mark.parametrize("member", [None, RuntimeError("secret")])
def test_list_is_returned_without_profile(client, listed, caplog, member):
	_login()
	listed([_account()], member=member)

	res = client.get("/api/v1/sub-accounts")

	assert (res.status_code, res.json()["sub_accounts"]) == (200, [_account()])
	assert "secret" not in caplog.text


@pytest.mark.parametrize(("types", "eligible"), [(("member",), True), (("obog",), True), (("sub_user",), False), (("admin",), False)])
def test_list_tells_whether_invite_is_possible(client, listed, types, eligible):
	_login()
	listed([], types=types)

	body = client.get("/api/v1/sub-accounts").json()

	assert (body["eligible"], body["can_invite"]) == (eligible, eligible)
