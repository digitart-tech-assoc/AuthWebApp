"""進級・卒業の確認の Discord への投稿と、回答ボタンの保存（#355）"""

from __future__ import annotations

import json
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import year_end as api
from app.core import shared_secret
from app.core.auth import get_current_principal
from app.core.exceptions import YearEndError
from app.core.profile_roles import ResolvedRoles, grade_only_role_ids
from app.db import year_end_repository as repo
from app.services import discord_client, year_end_posts

GRADE_ROLES = {"B3": "13", "B4": "14", "院生": "20", "M2": "22"}
GRADUATING = frozenset({"B4", "M2"})
SETTINGS = year_end_posts.PostSettings("7000", "token", ["1"], ["14", "22"])
SECRET = "test-shared-secret-0123456789"


@pytest.fixture
def configured(monkeypatch):
	monkeypatch.setenv("DISCORD_ANNOUNCEMENT_CHANNEL_ID", "7000")
	monkeypatch.setenv("DISCORD_TOKEN", "token")
	monkeypatch.setenv("MEMBER_ROLE_IDS", "1")
	monkeypatch.setattr(repo, "fetch_graduating_role_ids", lambda: ["14", "22"])


def test_mentions_only_roles_of_graduating_grades(configured):
	assert grade_only_role_ids(GRADUATING, ResolvedRoles(GRADE_ROLES, (), {})) == ["14", "22"]
	assert year_end_posts.load_settings() == SETTINGS


@pytest.mark.parametrize("roles", [{}, {"B4": "14"}, {"B4": "14", "院生": "20"}, {**GRADE_ROLES, "M2": "draft-1"}])
def test_no_role_when_a_grade_cannot_be_mentioned(roles):
	assert grade_only_role_ids(GRADUATING, ResolvedRoles(roles, (), {})) == []


@pytest.mark.parametrize("name", ["DISCORD_ANNOUNCEMENT_CHANNEL_ID", "DISCORD_TOKEN", "MEMBER_ROLE_IDS"])
def test_missing_setting_is_rejected(configured, monkeypatch, name):
	monkeypatch.setenv(name, "")
	monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)
	with pytest.raises(YearEndError) as error:
		year_end_posts.load_settings()
	assert error.value.code == "discord_not_configured"


def test_missing_grade_role_is_rejected(configured, monkeypatch):
	monkeypatch.setattr(repo, "fetch_graduating_role_ids", lambda: [])
	with pytest.raises(YearEndError) as error:
		year_end_posts.load_settings()
	assert error.value.code == "discord_not_configured"


@pytest.fixture
def posting(monkeypatch):
	"""投稿済みの状態を持つ、DB と Discord の代わり"""
	state = {"closes_on": date(2027, 3, 25), "notice_message_id": None, "question_message_id": None}
	send = AsyncMock(side_effect=[{"id": "m1"}, {"id": "m2"}])
	release = MagicMock()
	monkeypatch.setattr(repo, "claim_posting", lambda _: dict(state))
	monkeypatch.setattr(repo, "save_posted", lambda _, name, mid: state.update({f"{name}_message_id": mid}))
	monkeypatch.setattr(repo, "release_posting", release)
	monkeypatch.setattr(year_end_posts, "send_message_to_channel", send)
	return state, send, release


@pytest.mark.asyncio
async def test_posts_notice_and_buttons_once(posting, monkeypatch):
	monkeypatch.setenv("FRONTEND_ORIGIN", "https://a.example.com/, https://b.example.com")
	state, send, release = posting
	await year_end_posts.post_round(2026, SETTINGS)
	await year_end_posts.post_round(2026, SETTINGS)

	assert send.await_count == 2
	notice, question = (call.kwargs for call in send.await_args_list)
	assert notice["mention_role_ids"] == ["1"] and "<@&1>" in notice["content"] and "3 月 25 日" in notice["content"]
	assert notice["content"].endswith("\nhttps://a.example.com/year-end")
	assert "components" not in notice
	assert question["mention_role_ids"] == ["14", "22"] and "<@&14> <@&22>" in question["content"]
	assert [b["custom_id"] for b in question["components"][0]["components"]] == [
		"year_end:2026:graduate", "year_end:2026:graduate_school", "year_end:2026:other",
	]
	assert all(len(kwargs["nonce"]) <= 25 for kwargs in (notice, question)) and notice["nonce"] != question["nonce"]
	assert (state["notice_message_id"], state["question_message_id"]) == ("m1", "m2")
	assert release.call_count == 2


@pytest.mark.asyncio
async def test_retry_posts_only_the_rest(posting):
	state, send, release = posting
	send.side_effect = [{"id": "m1"}, httpx.ConnectError("down"), {"id": "m2"}]
	with pytest.raises(httpx.ConnectError):
		await year_end_posts.post_round(2026, SETTINGS)
	release.assert_called_once()
	await year_end_posts.post_round(2026, SETTINGS)
	assert [call.kwargs["nonce"] for call in send.await_args_list] == [
		"year-end-2026-notice", "year-end-2026-ask", "year-end-2026-ask",
	]
	assert state["question_message_id"] == "m2"


@pytest.mark.asyncio
async def test_message_payload_has_buttons_and_nonce():
	bodies = []

	def handler(request: httpx.Request) -> httpx.Response:
		bodies.append(json.loads(request.content))
		return httpx.Response(200, json={"id": "1"})

	buttons = year_end_posts.answer_buttons(2026)
	async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
		await discord_client.send_message_to_channel("7000", "t", content="c", client=client, components=buttons, nonce="n")
	assert bodies == [{"content": "c", "components": buttons, "nonce": "n", "enforce_nonce": True}]


@pytest.fixture
def admin(monkeypatch):
	main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "discord_id": "100", "app_role": "admin"}
	monkeypatch.setattr(api, "startable_year", lambda: 2026)
	monkeypatch.setattr(api, "review_year", lambda: 2026)
	monkeypatch.setattr(api, "is_valid_closing_date", lambda _: True)
	yield TestClient(main.app)
	main.app.dependency_overrides.clear()


@pytest.mark.parametrize(("error", "posted"), [(None, True), (httpx.ConnectError("down"), False)])
def test_start_keeps_the_round_even_if_posting_fails(admin, configured, monkeypatch, error, posted):
	monkeypatch.setattr(repo, "start_round", lambda *_: 3)
	monkeypatch.setattr(year_end_posts, "post_round", AsyncMock(side_effect=error))
	response = admin.post("/api/v1/year-end/start", json={"closes_on": "2027-03-25"})
	assert (response.status_code, response.json()["posted"]) == (200, posted)


def test_start_is_rejected_before_saving_when_not_configured(admin, monkeypatch):
	monkeypatch.delenv("DISCORD_ANNOUNCEMENT_CHANNEL_ID", raising=False)
	monkeypatch.setattr(repo, "fetch_graduating_role_ids", lambda: ["14", "22"])
	start = MagicMock()
	monkeypatch.setattr(repo, "start_round", start)
	response = admin.post("/api/v1/year-end/start", json={"closes_on": "2027-03-25"})
	assert (response.status_code, response.json()["detail"]["code"]) == (409, "discord_not_configured")
	start.assert_not_called()


@pytest.mark.parametrize(
	("error", "status"), [(None, 200), (YearEndError("already_posting"), 409), (httpx.ConnectError("down"), 502)],
)
def test_post_again(admin, configured, monkeypatch, error, status):
	monkeypatch.setattr(year_end_posts, "post_round", AsyncMock(side_effect=error))
	assert admin.post("/api/v1/year-end/post").status_code == status


def test_post_is_admin_only():
	main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "discord_id": "1", "app_role": "member"}
	try:
		assert TestClient(main.app).post("/api/v1/year-end/post").status_code == 403
	finally:
		main.app.dependency_overrides.clear()


@pytest.mark.parametrize(
	("token", "answer", "error", "status"),
	[
		(SECRET, "graduate", None, 200),
		(SECRET, "graduate", YearEndError("not_target"), 409),
		(SECRET, "leave", None, 422),
		("wrong", "graduate", None, 401),
	],
)
def test_button_answer_is_internal_only(monkeypatch, token, answer, error, status):
	save = MagicMock(side_effect=error)
	monkeypatch.setattr(shared_secret, "SHARED_SECRET", SECRET)
	monkeypatch.setattr(repo, "save_button_answer", save)
	response = TestClient(main.app).post(
		"/api/v1/year-end/internal/answer",
		json={"fiscal_year": 2026, "discord_id": "1", "answer": answer},
		headers={"Authorization": f"Bearer {token}"},
	)
	assert response.status_code == status
	assert save.called == (status in (200, 409))
