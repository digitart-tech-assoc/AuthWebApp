"""本人の届け出（留年・休学、退学・転出）の API（#356）"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import year_end as api
from app.core.auth import get_current_principal
from app.core.exceptions import YearEndError
from app.db import year_end_repository as repo

URL = "/api/v1/year-end/me"


@pytest.fixture
def client(monkeypatch):
	monkeypatch.setattr(api, "review_year", lambda: 2026)

	def login(role="member", discord_id="100"):
		main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "discord_id": discord_id, "app_role": role}
		return TestClient(main.app)

	yield login
	main.app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["none", "pre_member"])
def test_members_only(client, role):
	user = client(role)
	assert user.get(URL).status_code == 403
	assert user.put(URL, json={"answer": "stay"}).status_code == 403


def test_reads_and_saves_only_own_answer(client, monkeypatch):
	get, save = MagicMock(return_value={"answer": None}), MagicMock()
	monkeypatch.setattr(repo, "get_own_answer", get)
	monkeypatch.setattr(repo, "save_own_answer", save)
	user = client()
	assert user.get(URL).json() == {"answer": None}
	get.assert_called_once_with(2026, "100")
	for body in (
		{"answer": "stay"},
		{"answer": "leave", "after_leaving": "obog", "discord_id": "999"},
		{"answer": None},
	):
		assert user.put(URL, json=body).status_code == 200
	assert [call.args for call in save.call_args_list] == [
		(2026, "100", "stay", None), (2026, "100", "leave", "obog"), (2026, "100", None, None),
	]


@pytest.mark.parametrize("body", [
	{}, {"answer": "graduate"}, {"answer": "leave"}, {"answer": "stay", "after_leaving": "obog"},
	{"answer": None, "after_leaving": "obog"}, {"answer": "leave", "after_leaving": "other"},
])
def test_invalid_combination_is_rejected(client, monkeypatch, body):
	save = MagicMock()
	monkeypatch.setattr(repo, "save_own_answer", save)
	assert client().put(URL, json=body).status_code == 422
	save.assert_not_called()


@pytest.mark.parametrize("code", ["closed", "not_member"])
def test_tells_why_it_is_rejected(client, monkeypatch, code):
	monkeypatch.setattr(repo, "save_own_answer", MagicMock(side_effect=YearEndError(code)))
	response = client().put(URL, json={"answer": "stay"})
	assert (response.status_code, response.json()["detail"]["code"]) == (409, code)


def test_account_without_discord_is_rejected(client):
	assert client(discord_id=None).get(URL).status_code == 401
