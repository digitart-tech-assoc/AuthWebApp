"""本人の届け出（留年・休学、退学・転出）の API（#356・#357）"""

from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import year_end as api
from app.core.auth import get_current_principal
from app.core.exceptions import YearEndError
from app.db import year_end_repository as repo
from app.services import year_end_posts

URL = "/api/v1/year-end/me"


@pytest.fixture
def client(monkeypatch):
	monkeypatch.setattr(api, "review_year", lambda: 2026)
	monkeypatch.setattr(api, "academic_year", lambda: 2027)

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
	get, save = MagicMock(return_value={"answer": None}), MagicMock(return_value=False)
	monkeypatch.setattr(repo, "get_own_answer", get)
	monkeypatch.setattr(repo, "save_own_answer", save)
	user = client()
	assert user.get(URL).json() == {"answer": None}
	get.assert_called_once_with(2026, 2027, "100")
	for body in (
		{"answer": "stay"},
		{"answer": "leave", "after_leaving": "obog", "discord_id": "999"},
		{"answer": None},
	):
		assert user.put(URL, json=body).status_code == 200
	assert [call.args for call in save.call_args_list] == [
		(2026, 2027, "100", "stay", None), (2026, 2027, "100", "leave", "obog"), (2026, 2027, "100", None, None),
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


class _Cursor:
	"""会員の行・確認の締め切り・（受付期間の外なら）届け出済みの退学・転出の年度・今の回答を順に返す"""

	def __init__(self, closes_on, before, leave_year):
		leave = [] if closes_on == OPEN else [leave_year and (leave_year,)]
		self._rows = iter([(1,), closes_on and (closes_on,), *leave, before])
		self.saved = None

	def __enter__(self):
		return self

	def __exit__(self, *args):
		return False

	def execute(self, sql, params=None):
		if "INSERT INTO year_end_responses" in sql:
			self.saved = params

	def fetchone(self):
		return next(self._rows)


@pytest.fixture
def save(monkeypatch):
	def run(closes_on, before, *answer, leave_year=None):
		if before is not None:
			before = (*before, ANSWERED_AT, None, None)[:5]
		cur = _Cursor(closes_on, before, leave_year)
		conn = MagicMock()
		conn.__enter__.return_value = conn
		conn.__exit__.return_value = False
		conn.cursor.return_value = cur
		monkeypatch.setattr(repo, "_connect", lambda: conn)
		result = repo.save_own_answer(2026, 2027, "100", *answer)
		return result, cur.saved[0]

	return run


OPEN, CLOSED = date(2999, 1, 1), date(2000, 1, 1)
ANSWERED_AT = datetime(2027, 3, 5, tzinfo=timezone.utc)


@pytest.mark.parametrize(("closes_on", "year"), [(OPEN, 2026), (CLOSED, 2027), (None, 2027)])
def test_leave_is_accepted_anytime(save, closes_on, year):
	assert save(closes_on, None, "leave", "obog") == (True, year)


@pytest.mark.parametrize("answer", [("leave", "withdraw"), (None, None)])
def test_leave_of_previous_year_can_be_changed_and_cancelled(save, answer):
	assert save(CLOSED, ("leave", "obog"), *answer, leave_year=2026)[1] == 2026


@pytest.mark.parametrize("closes_on", [CLOSED, None])
@pytest.mark.parametrize(("before", "answer"), [(None, "stay"), (None, None), (("graduate", None), None)])
def test_others_are_rejected_out_of_the_period(save, closes_on, before, answer):
	with pytest.raises(YearEndError) as error:
		save(closes_on, before, answer, None)
	assert error.value.code == "closed"


@pytest.mark.parametrize(("before", "answer", "is_new"), [
	(("leave", "obog"), ("leave", "obog"), False),
	(("leave", "obog"), ("leave", "withdraw"), True),
	(("leave", "obog"), (None, None), False),
])
def test_tells_if_admins_should_be_notified(save, before, answer, is_new):
	assert save(None, before, *answer)[0] is is_new


@pytest.mark.parametrize("is_new", [True, False])
def test_new_leave_is_notified(client, monkeypatch, is_new):
	notify = AsyncMock()
	monkeypatch.setattr(repo, "save_own_answer", lambda *_: is_new)
	monkeypatch.setattr(year_end_posts, "notify_leave", notify)
	assert client().put(URL, json={"answer": "leave", "after_leaving": "obog"}).status_code == 200
	assert notify.await_count == int(is_new)


@pytest.mark.asyncio
async def test_notification_has_no_personal_information_and_never_fails(monkeypatch, caplog):
	send = AsyncMock(side_effect=httpx.ConnectError("down"))
	monkeypatch.setattr(year_end_posts, "send_message_to_channel", send)
	monkeypatch.setenv("DISCORD_SYSTEM_ADMIN_CHANNEL_ID", "7000")
	monkeypatch.setenv("DISCORD_TOKEN", "token")
	monkeypatch.setenv("FRONTEND_ORIGIN", "https://a.example.com")
	await year_end_posts.notify_leave()
	send.assert_awaited_once_with(
		"7000", "token",
		content="退学・転出の届け出がありました。会員管理で確認してください。\nhttps://a.example.com/members",
	)
	monkeypatch.delenv("DISCORD_SYSTEM_ADMIN_CHANNEL_ID")
	caplog.clear()
	await year_end_posts.notify_leave()
	assert send.await_count == 1
	assert "DISCORD_SYSTEM_ADMIN_CHANNEL_ID" in caplog.text


def test_pending_leaves_is_admin_only(client, monkeypatch):
	monkeypatch.setattr(repo, "count_pending_leaves", lambda: [{"fiscal_year": 2026, "count": 2}])
	assert client().get("/api/v1/year-end/pending-leaves").status_code == 403
	response = client("admin").get("/api/v1/year-end/pending-leaves")
	assert response.json() == {"years": [{"fiscal_year": 2026, "count": 2}]}
