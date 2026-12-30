"""進級・卒業の確認の対象者・回答の保存と、管理者の一覧（#354）"""

from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import year_end as api
from app.core import year_end
from app.core.auth import get_current_principal
from app.core.exceptions import YearEndError
from app.db import year_end_repository as repo
from app.services import year_end_posts

MARCH = datetime(2027, 3, 10, tzinfo=timezone.utc)


@pytest.mark.parametrize(
	("student_number", "grade", "kind"),
	[
		("1A123001", 4, "graduating"),
		("3A125001", 2, "graduating"),
		("1A124001", 3, "continuing"),
		("3A126001", 1, "continuing"),
		("4A125001", 2, "continuing"),
		("4A124001", 3, "review"),  # 博士課程の最終学年
		("1A123001", None, "review"),
		("2A126001", 1, "review"),
		(None, None, "review"),
	],
)
def test_classify(student_number, grade, kind):
	assert year_end.classify(student_number, grade) == kind


@pytest.mark.parametrize(
	("now", "expected"),
	[
		(datetime(2027, 1, 31, 14, 59, tzinfo=timezone.utc), None),
		(datetime(2027, 1, 31, 15, 0, tzinfo=timezone.utc), 2026),
		(datetime(2027, 3, 31, 14, 59, tzinfo=timezone.utc), 2026),
		(datetime(2027, 3, 31, 15, 0, tzinfo=timezone.utc), None),
	],
)
def test_can_start_only_in_february_and_march(now, expected):
	assert year_end.startable_year(now) == expected


@pytest.mark.parametrize(("month", "expected"), [(3, 2026), (4, 2026), (5, 2027)])
def test_april_still_handles_the_previous_year(month, expected):
	assert year_end.review_year(datetime(2027, month, 10, tzinfo=timezone.utc)) == expected


def test_closing_date_and_open_period():
	assert [year_end.is_valid_closing_date(date(2027, m, d), MARCH) for m, d in ((3, 9), (3, 10), (4, 30), (5, 1))] == [
		False, True, True, False,
	]
	assert year_end.is_open(date(2027, 3, 10), datetime(2027, 3, 10, 14, 59, tzinfo=timezone.utc))
	assert not year_end.is_open(date(2027, 3, 10), datetime(2027, 3, 10, 15, 0, tzinfo=timezone.utc))
	assert not year_end.is_open(None)


@pytest.fixture
def cur(monkeypatch):
	conn = MagicMock()
	conn.__enter__.return_value = conn
	conn.__exit__.return_value = False
	cursor = conn.cursor.return_value.__enter__.return_value
	conn.cursor.return_value.__exit__.return_value = False
	cursor.connection_mock = conn
	monkeypatch.setattr(repo, "_connect", lambda: conn)
	return cursor


def test_start_saves_current_members_with_kind(cur):
	cur.rowcount = 1
	cur.fetchall.return_value = [("1", "1A123001", 4), ("2", "1A124001", 3), ("3", None, None)]
	assert repo.start_round(2026, date(2027, 3, 25), "100") == 3
	saved = [c.args[1] for c in cur.execute.call_args_list if "INSERT INTO year_end_responses" in c.args[0]]
	assert saved == [(2026, "1", "graduating", 4), (2026, "2", "continuing", 3), (2026, "3", "review", None)]
	cur.connection_mock.commit.assert_called_once()


def test_start_twice_is_rejected(cur):
	cur.rowcount = 0
	with pytest.raises(YearEndError) as error:
		repo.start_round(2026, date(2027, 3, 25), "100")
	assert error.value.code == "already_started"
	cur.connection_mock.commit.assert_not_called()


@pytest.mark.parametrize(
	("fiscal_year", "started", "expected"),
	[(2026, True, True), (2025, True, True), (2024, True, False), (2026, False, False)],
)
def test_overview_lists_members_joined_after_start(cur, monkeypatch, fiscal_year, started, expected):
	joined = datetime(2027, 3, 12, 3, 0, tzinfo=timezone.utc)
	monkeypatch.setattr(repo, "academic_year", lambda: 2026)
	cur.fetchone.return_value = (date(2027, 3, 25), MARCH, True) if started else None
	cur.fetchall.side_effect = [[(fiscal_year,)], [], [("9", "見本 九", "sample_9", "1A124009", 3, joined)]]
	assert repo.get_overview(fiscal_year)["untargeted"] == ([{
		"discord_id": "9", "name": "見本 九", "discord_name": "sample_9",
		"student_number": "1A124009", "grade": 3, "member_since": joined.isoformat(),
	}] if expected else [])


@pytest.fixture
def client():
	def login(role):
		main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "discord_id": "100", "app_role": role}
		return TestClient(main.app)

	yield login
	main.app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["none", "pre_member", "member", "sub_user", "obog"])
def test_only_admin(client, role):
	user = client(role)
	assert user.get("/api/v1/year-end").status_code == 403
	assert user.post("/api/v1/year-end/start", json={"closes_on": "2027-03-25"}).status_code == 403


@pytest.mark.parametrize(
	("year", "valid", "code"),
	[(None, True, "not_in_season"), (2026, False, "invalid_closing_date")],
)
def test_start_is_rejected_out_of_season_or_with_invalid_date(client, monkeypatch, year, valid, code):
	start = MagicMock()
	monkeypatch.setattr(api, "startable_year", lambda: year)
	monkeypatch.setattr(api, "is_valid_closing_date", lambda _: valid)
	monkeypatch.setattr(repo, "start_round", start)
	monkeypatch.setattr(year_end_posts, "load_settings", MagicMock())
	response = client("admin").post("/api/v1/year-end/start", json={"closes_on": "2027-03-25"})
	assert (response.status_code, response.json()["detail"]["code"]) == (409, code)
	start.assert_not_called()


@pytest.mark.parametrize(("round_", "expected"), [(None, True), ({"closes_on": "2027-03-25"}, False)])
def test_overview_tells_if_it_can_start(client, monkeypatch, round_, expected):
	monkeypatch.setattr(api, "review_year", lambda: 2026)
	monkeypatch.setattr(api, "startable_year", lambda: 2026)
	monkeypatch.setattr(repo, "get_overview", lambda y: {"fiscal_year": y, "years": [2025], "round": round_, "members": []})
	body = client("admin").get("/api/v1/year-end").json()
	assert (body["fiscal_year"], body["years"], body["can_start"]) == (2026, [2026, 2025], expected)


def test_personal_information_is_not_logged(client, monkeypatch, caplog):
	monkeypatch.setattr(repo, "get_overview", MagicMock(side_effect=RuntimeError("見本 一")))
	with caplog.at_level("DEBUG"):
		response = client("admin").get("/api/v1/year-end")
	assert response.status_code == 500
	assert "見本" not in caplog.text + response.text
