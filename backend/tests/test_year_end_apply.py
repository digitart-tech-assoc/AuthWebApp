"""進級・卒業の回答の一括反映（#358）

DB への反映の内容は、実際の PostgreSQL を使う test_schema_from_alembic.py で確認する。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import roles as roles_api
from app.core.auth import get_current_principal
from app.core.exceptions import MembershipAssignmentError, YearEndError
from app.core.year_end import decide_action, needs_new_student_number
from app.db import year_end_repository as repo

URL = "/api/v1/year-end/apply"
BODY = {"fiscal_year": 2026, "plan_token": "t"}


@pytest.mark.parametrize(("kind", "answer", "number", "before", "grade", "action"), [
	("graduating", "graduate", "1A123001", 4, 4, "obog"),
	("graduating", "graduate_school", "1A123001", 4, 4, "keep"),
	("graduating", "stay", "1A123001", 4, 4, "keep"),
	("graduating", "other", "1A123001", 4, 4, "manual"),
	("graduating", None, "1A123001", 4, 4, "manual"),
	("continuing", None, "1A124001", 3, 3, "grade_up"),
	("continuing", "stay", "1A124001", 3, 3, "keep"),
	("continuing", "leave", "1A124001", 3, 3, "manual"),
	# 確認を始めた後に、本人が学年を変えた人
	("continuing", None, "1A124001", 3, 4, "keep"),
	("continuing", None, "1A124001", 3, None, "keep"),
	# 確認を始めた後に学生番号を変え、上の学年がなくなった人
	("continuing", None, "3A125001", 2, 2, "manual"),
	("review", None, "4A124001", 3, 3, "manual"),
	(None, "leave", None, None, None, "manual"),
])
def test_decide_action(kind, answer, number, before, grade, action):
	values = dict(kind=kind, answer=answer, student_number=number, grade_before=before, grade=grade)
	assert decide_action(**values, is_applied=False) == action
	assert decide_action(**values, is_applied=True) == "applied"


def test_plan_token_changes_only_with_changes_to_apply():
	base = [("1", "obog", 4), ("2", "grade_up", 3), ("3", "manual", None)]
	assert repo._plan_token(base) == repo._plan_token([("2", "grade_up", 3), ("4", None, None), ("1", "obog", 4)])
	for other in ([("1", "obog", 4)], [("1", "obog", 4), ("2", "grade_up", 2)], [*base, ("4", "obog", 4)]):
		assert repo._plan_token(base) != repo._plan_token(other)


@pytest.fixture
def client():
	def login(role):
		main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "s", "discord_id": "100", "app_role": role}
		return TestClient(main.app)

	yield login
	main.app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["member", "obog", "sub_user"])
def test_only_admin(client, role):
	assert client(role).post(URL, json=BODY).status_code == 403


def test_applies_and_returns_counts(client, monkeypatch):
	apply = MagicMock(return_value={"obog": 2, "grade_up": 3})
	monkeypatch.setattr(repo, "apply_round", apply)
	control = roles_api.BotRoleControl(frozenset({"104"}), frozenset(), 0)
	monkeypatch.setattr(roles_api, "fetch_bot_role_control", AsyncMock(return_value=control))
	assert client("admin").post(URL, json=BODY).json() == {"ok": True, "obog": 2, "grade_up": 3}
	year, token, audit, unmanageable = apply.call_args.args
	assert (year, token, audit.operation, audit.actor_discord_id) == (2026, "t", "year_end_apply", "100")
	assert unmanageable == {"104"}


@pytest.mark.parametrize("code", ["still_open", "plan_changed", "obog_role_not_configured"])
def test_tells_why_it_is_rejected(client, monkeypatch, code):
	monkeypatch.setattr(repo, "apply_round", MagicMock(side_effect=YearEndError(code)))
	response = client("admin").post(URL, json=BODY)
	assert (response.status_code, response.json()["detail"]["code"]) == (409, code)


def test_tells_who_has_invalid_membership(client, monkeypatch):
	error = MembershipAssignmentError(MembershipAssignmentError.EXCLUSIVE, "200", ("obog", "sub_user"))
	monkeypatch.setattr(repo, "apply_round", MagicMock(side_effect=error))
	response = client("admin").post(URL, json=BODY)
	detail = response.json()["detail"]
	assert (response.status_code, detail["code"], detail["discord_id"]) == (409, "membership_assignment_invalid", "200")


@pytest.mark.parametrize(("answer", "number", "before", "grade", "expected"), [
	("graduate_school", "1A123001", 4, 4, True),
	("graduate_school", "3A127001", 4, 1, False),
	# 学生番号の先頭だけでなく学年でも判定する（博士課程に進んだ人）
	("graduate_school", "4A127001", 2, 1, False),
	("graduate", "1A123001", 4, 4, False),
	(None, "1A123001", 4, 4, False),
])
def test_needs_new_student_number(answer, number, before, grade, expected):
	assert needs_new_student_number(answer=answer, student_number=number, grade_before=before, grade=grade) is expected
