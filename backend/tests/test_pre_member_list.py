"""GET /api/v1/members/pre_member/list のテスト"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import members as members_api
from app.core.auth import get_current_principal
from app.db import membership_repository as repo
from app.services import discord_client


def _member(discord_id, username=None, display_name=None, has_left=False):
	"""DB から取得した 1 人分（Discord の名前に関わる項目だけ）"""
	return {
		"discord_id": discord_id, "discord_username": username, "discord_display_name": display_name, "has_left": has_left,
	}


@pytest.fixture
def fetch(monkeypatch):
	"""全メンバーの一覧の取得を差し替える"""
	mock = AsyncMock(return_value=[
		{"user_id": "100", "username": "new_100", "display_name": "見本"},
		{"user_id": "200", "username": "new_200", "display_name": "new_200"},
	])
	monkeypatch.setattr(members_api, "fetch_all_guild_members", mock)
	monkeypatch.setattr(members_api, "DISCORD_TOKEN", "token")
	monkeypatch.setattr(members_api, "DISCORD_GUILD_ID", "1")
	return mock


async def _names(monkeypatch, *members):
	"""一覧の応答の {Discord ID: (ユーザー名, 表示名)}"""
	monkeypatch.setattr(members_api, "get_pre_member_list_with_users", lambda search, include_joined: list(members))
	response = await members_api.get_pre_member_list(search=None, include_joined=False, _principal={})
	assert response["ok"] is True
	# DB から受け取った内部の項目は、応答に含めない
	assert all("has_left" not in m for m in response["data"])
	return {m["discord_id"]: (m["discord_username"], m["discord_display_name"]) for m in response["data"]}


@pytest.mark.asyncio
async def test_discord_is_not_called_when_all_names_are_saved(monkeypatch, fetch):
	"""ユーザー名は表示名に置き換えない（検索と、同じ名前の人の見分けに使う。#425）"""
	names = await _names(monkeypatch, _member("100", "sample_user", "見本"), _member("200", "other", None))
	assert names == {"100": ("sample_user", "見本"), "200": ("other", None)}
	fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_names_are_fetched_at_once(monkeypatch, fetch):
	"""名前がない人が何人いても、全メンバーの一覧を 1 回だけ取得する（#453）。保存した名前は変えない"""
	names = await _names(
		monkeypatch, _member("100"), _member("200"), _member("300"), _member("400", "saved", "保存済み"),
	)
	assert names == {
		"100": ("new_100", "見本"), "200": ("new_200", "new_200"),
		"300": ("(ユーザー情報取得失敗)", None), "400": ("saved", "保存済み"),
	}
	fetch.assert_awaited_once_with("1", "token")


@pytest.mark.asyncio
async def test_discord_is_not_called_for_members_who_left(monkeypatch, fetch):
	"""抜けた人は全メンバーの一覧にいないため、読み込みのたびに取得しない"""
	names = await _names(monkeypatch, _member("300", has_left=True), _member("400", "saved", "保存済み", has_left=True))
	assert names == {"300": ("(ユーザー情報取得失敗)", None), "400": ("saved", "保存済み")}
	fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_is_returned_when_discord_fails(monkeypatch, fetch, caplog):
	fetch.side_effect = RuntimeError("secret 100")
	names = await _names(monkeypatch, _member("100"), _member("400", "saved", "保存済み"))
	assert names == {"100": ("(ユーザー情報取得失敗)", None), "400": ("saved", "保存済み")}
	assert "secret" not in caplog.text


@pytest.mark.asyncio
async def test_saved_names_are_returned_without_token(monkeypatch, fetch):
	monkeypatch.setattr(members_api, "DISCORD_TOKEN", "")
	names = await _names(monkeypatch, _member("100"), _member("400", "saved", "保存済み"))
	assert names == {"100": ("(token not configured)", None), "400": ("saved", "保存済み")}
	fetch.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
	("nick", "global_name", "expected"),
	[
		("ニックネーム", "表示名", "ニックネーム"),
		(None, "表示名", "表示名"),
		(None, None, "sample_user"),
	],
)
async def test_display_name_falls_back_to_global_name_then_username(monkeypatch, nick, global_name, expected):
	"""ほかのメンバー取得と同じ「ニックネーム → 表示名 → ユーザー名」の順で決める（#425）"""
	body = {"nick": nick, "roles": [], "user": {"id": "100", "username": "sample_user", "global_name": global_name}}
	response = httpx.Response(200, json=body, request=httpx.Request("GET", "https://discord.example"))
	monkeypatch.setattr(discord_client, "_request", AsyncMock(return_value=response))

	member = await discord_client.fetch_guild_member("1", "100", "token")

	assert (member["username"], member["display_name"]) == ("sample_user", expected)


@pytest.mark.parametrize(
	("email", "form_type", "expected"),
	[
		("aa125001@aoyama.ac.jp", "aoyama-student", "1A125001"),
		("sa125001@aoyama.ac.jp", "aoyama-student", "SA125001"),
		("aa125001@example.com", "aoyama-student", None),
		("xa125001@aoyama.ac.jp", "aoyama-student", None),
		("aa125001@aoyama.ac.jp", "prospective-student", None),
		(None, None, None),
	],
)
def test_student_number_is_derived_only_for_aoyama_students(email, form_type, expected):
	assert repo.student_number_from_email(email, form_type) == expected


@pytest.mark.parametrize(
	("now", "year"),
	[
		(datetime(2026, 3, 31, 14, 59, tzinfo=timezone.utc), 2025),
		(datetime(2026, 3, 31, 15, 0, tzinfo=timezone.utc), 2026),
	],
)
def test_fiscal_year_starts_on_april_first_in_tokyo(now, year):
	assert repo.fiscal_year_start(now).isoformat() == f"{year}-04-01T00:00:00+09:00"


@pytest.fixture
def rows(monkeypatch):
	"""DB が返す行を差し替え、実行した SQL の引数を返す"""
	conn = MagicMock()
	conn.__enter__.return_value = conn
	cursor = conn.cursor.return_value.__enter__.return_value
	monkeypatch.setattr(repo, "_connect", lambda: conn)
	return cursor


def test_list_adds_application_and_join_status(rows):
	day = datetime(2026, 4, 10, tzinfo=timezone.utc)
	rows.fetchall.return_value = [
		("1", day, True, "pre_member", "見本 一", "aa125001@aoyama.ac.jp", "aoyama-student", None, None, None, False),
		("2", day, False, "pre_member", None, None, None, None, None, None, False),
		("3", day, True, "pre_member", None, None, None, None, None, None, False),
		("3", day, True, "member", None, None, None, None, None, None, False),
		("4", day, True, "member", "見本 四", "aa125004@aoyama.ac.jp", "aoyama-student", "1A125999", None, None, False),
		("5", day, True, "member", "見本 五", "aa125005@aoyama.ac.jp", "aoyama-student", None, None, None, False),
	]

	one, two, three, four, five = repo.get_pre_member_list_with_users(include_joined=True)

	assert (one["name"], one["student_number"], one["form_type"]) == ("見本 一", "1A125001", "aoyama-student")
	assert (one["join_status"], one["assigned_at"], one["joined_at"]) == ("not_applied", day.isoformat(), None)
	assert (two["name"], two["student_number"], two["form_type"]) == (None, None, None)
	assert (three["join_status"], three["assigned_at"], three["joined_at"]) == ("completed", None, day.isoformat())
	# 本入会を終えた人は、プロフィールの学生番号を優先し、なければ申請から求める
	assert (four["student_number"], five["student_number"]) == ("1A125999", "1A125005")
	assert "email" not in one


def test_joined_members_are_excluded_by_default(rows):
	rows.fetchall.return_value = []
	repo.get_pre_member_list_with_users()
	assert rows.execute.call_args.args[1]["include_joined"] is False


@pytest.fixture
def client(monkeypatch):
	monkeypatch.setattr(members_api, "DISCORD_TOKEN", "")
	yield TestClient(main.app)
	main.app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["none", "pre_member", "member", "sub_user", "obog"])
def test_only_admin_can_get_the_list(client, monkeypatch, role):
	get = MagicMock()
	monkeypatch.setattr(members_api, "get_pre_member_list_with_users", get)
	main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "app_role": role}

	assert client.get("/api/v1/members/pre_member/list").status_code == 403
	get.assert_not_called()


def test_personal_information_is_not_logged(client, rows, caplog):
	main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "app_role": "admin"}
	rows.fetchall.return_value = [
		("1", None, False, "pre_member", "見本 一", "aa125001@aoyama.ac.jp", "aoyama-student", None, None, None, False),
	]
	with caplog.at_level("DEBUG"):
		ok = client.get("/api/v1/members/pre_member/list?include_joined=true")
		rows.fetchall.side_effect = RuntimeError("見本 一 aa125001@aoyama.ac.jp")
		failed = client.get("/api/v1/members/pre_member/list")

	assert ok.json()["data"][0]["student_number"] == "1A125001"
	assert failed.status_code == 400
	for text in ("見本", "aa125001", "1A125001"):
		assert text not in caplog.text
		assert text not in failed.text
