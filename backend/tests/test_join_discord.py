"""仮入会の申請と Discord アカウントの結び付け（#347）"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import join as join_api
from app.core.auth import get_current_principal
from app.core.config import JOIN_DISCORD_RATE_LIMIT
from app.db import otp_repository
from app.services import discord_client
from app.utils.otp import hash_otp_code

LINK_TOKEN, PROVIDER_TOKEN = "dummy-link", "dummy-provider"
BODY = {"link_token": LINK_TOKEN, "provider_token": PROVIDER_TOKEN}


@pytest.fixture
def linked(monkeypatch):
	calls: list[tuple] = []
	monkeypatch.setattr(join_api.repository, "link_discord_account", lambda *args: calls.append(args) or True)
	return calls


@pytest.fixture
def add_member(monkeypatch):
	monkeypatch.setenv("DISCORD_TOKEN", "bot")
	monkeypatch.setenv("DISCORD_GUILD_ID", "1")
	mock = AsyncMock()
	monkeypatch.setattr(join_api, "add_guild_member", mock)
	return mock


@pytest.fixture
def client():
	main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "discord_id": "100", "app_role": "none"}
	yield TestClient(main.app)
	main.app.dependency_overrides.clear()


def test_links_principal_and_adds_to_server(client, linked, add_member):
	# リクエストに Discord ID を入れても使わない
	res = client.post("/api/v1/join/discord", json={**BODY, "discord_id": "999"})

	assert (res.status_code, res.json()) == (200, {"joined": True})
	assert linked == [(join_api._hash_link_token(LINK_TOKEN), "100")]
	add_member.assert_awaited_once_with("1", "100", PROVIDER_TOKEN, "bot")


def test_link_is_kept_when_joining_fails(client, linked, add_member, caplog):
	add_member.side_effect = RuntimeError(PROVIDER_TOKEN)

	res = client.post("/api/v1/join/discord", json=BODY)

	assert (res.status_code, res.json()) == (200, {"joined": False})
	assert len(linked) == 1
	assert PROVIDER_TOKEN not in caplog.text and LINK_TOKEN not in caplog.text


def test_invalid_token_does_not_join(client, monkeypatch, add_member):
	monkeypatch.setattr(join_api.repository, "link_discord_account", lambda *args: False)

	assert client.post("/api/v1/join/discord", json=BODY).status_code == 400
	add_member.assert_not_called()


def test_discord_account_is_required(client, linked, add_member):
	main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "discord_id": None, "app_role": "none"}
	assert client.post("/api/v1/join/discord", json=BODY).status_code == 401
	assert linked == []


def test_rate_limit(client, linked, add_member):
	statuses = [client.post("/api/v1/join/discord", json=BODY).status_code for _ in range(JOIN_DISCORD_RATE_LIMIT + 1)]
	assert statuses == [200] * JOIN_DISCORD_RATE_LIMIT + [429]


def test_verify_returns_link_token_and_saves_only_hash(client, monkeypatch):
	saved: dict = {}
	monkeypatch.delenv("DISCORD_TOKEN", raising=False)
	monkeypatch.setattr(join_api.repository, "verify_otp", lambda **kwargs: saved.update(kwargs))

	res = client.post("/api/v1/join/verify", json={"join_request_id": "r", "otp_code": "000000"})

	token = res.json()["discord_link_token"]
	assert saved["link_token_hash"] == join_api._hash_link_token(token)
	assert token not in str(saved)


def test_failed_verification_returns_no_token(client, monkeypatch):
	def reject(**kwargs):
		raise ValueError("Invalid OTP code")

	monkeypatch.setattr(join_api.repository, "verify_otp", reject)
	res = client.post("/api/v1/join/verify", json={"join_request_id": "r", "otp_code": "000000"})
	assert (res.status_code, "discord_link_token" in res.json()) == (400, False)


class _Cursor:
	"""verify_otp が発行する SQL のうち、OTP の行だけを返す"""

	def __init__(self, code):
		self.executed: list[tuple] = []
		self._otp = ("otp", hash_otp_code(code), datetime.now(timezone.utc) + timedelta(minutes=5), 0, None)
		self._row = None

	def execute(self, sql, params=None):
		self.executed.append((" ".join(sql.split()), params))
		self._row = self._otp if "FROM email_verifications" in sql else ({}, None, None, None, None) if "SELECT metadata" in sql else None

	def fetchone(self):
		return self._row

	def __enter__(self):
		return self

	def __exit__(self, *args):
		return False


@pytest.mark.parametrize(("entered", "saved"), [("000000", True), ("111111", False)])
def test_token_is_saved_only_after_verification(monkeypatch, entered, saved):
	cursor = _Cursor("000000")

	class Conn:
		def cursor(self):
			return cursor

		def commit(self):
			pass

		def rollback(self):
			pass

		def __enter__(self):
			return self

		def __exit__(self, *args):
			return False

	monkeypatch.setattr(otp_repository, "_connect", Conn)
	try:
		otp_repository.verify_otp("r", entered, link_token_hash="hash")
	except ValueError:
		assert not saved

	assert any("SET link_token_hash" in sql for sql, _ in cursor.executed) is saved


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "ok"), [(201, True), (204, True), (403, False)])
async def test_add_guild_member(status, ok):
	requests: list[httpx.Request] = []

	def handle(request):
		requests.append(request)
		return httpx.Response(status)

	async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
		call = discord_client.add_guild_member("1", "100", PROVIDER_TOKEN, "bot", client=http)
		if ok:
			await call
		else:
			with pytest.raises(httpx.HTTPStatusError):
				await call

	assert (requests[0].method, requests[0].url.path.endswith("/guilds/1/members/100")) == ("PUT", True)
	assert requests[0].headers["Authorization"] == "Bot bot"
	assert PROVIDER_TOKEN not in str(requests[0].url)
