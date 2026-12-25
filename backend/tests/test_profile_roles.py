"""学生プロフィールの内容を Discord のロールに反映する処理のテスト（#351）"""

from __future__ import annotations

import json
import re

import pytest

from app.core.profile_roles import RolePlan, department_role_plan
from app.db import student_repository
from app.db.profile_role_repository import apply_role_plans
from app.scripts import sync_profile_roles as script
from app.services import profile_role_sync as sync
from tests.request_factory import TEST_AUDIT

DEPARTMENT_ROLES = {"見本学部 A学科": "101", "見本学部 B学科": "102"}


@pytest.fixture(autouse=True)
def department_env(monkeypatch):
	monkeypatch.setenv("DEPARTMENT_ROLE_IDS", json.dumps(DEPARTMENT_ROLES))


# --- 対応表 ---

@pytest.mark.parametrize(("department", "desired"), [
	("見本学部 A学科", {"101"}), (" 見本学部 B学科 ", {"102"}), ("手入力した学科", set()), ("", set()),
])
def test_department_plan(department, desired):
	assert department_role_plan(department) == RolePlan(frozenset({"101", "102"}), frozenset(desired))


@pytest.mark.parametrize("raw", ["", " ", "{}"])
def test_no_plan_without_setting(monkeypatch, raw):
	monkeypatch.setenv("DEPARTMENT_ROLE_IDS", raw)
	assert department_role_plan("見本学部 A学科") is None


@pytest.mark.parametrize("raw", [
	"{broken", "[]", '"101"', '{"見本学部 A学科": 101}', '{"見本学部 A学科": "abc"}',
	'{"見本学部 A学科": "101", "見本学部 B学科": null}', '{"見本学部 A学科": [["101"]]}',
])
def test_invalid_setting_changes_nothing(monkeypatch, caplog, raw):
	monkeypatch.setenv("DEPARTMENT_ROLE_IDS", raw)
	assert department_role_plan("見本学部 A学科") is None
	assert "DEPARTMENT_ROLE_IDS is not a valid JSON" in caplog.text


# --- DB の割当 ---

class _Cursor:
	"""role_member_assignments と監査ログだけを持つ擬似カーソル"""

	def __init__(self, held=(), existing=None, targets=()):
		self.held = set(held)
		self.existing = existing
		self.targets = list(targets)
		self.logs = []
		self.rowcount = 0
		self._row = None

	def __enter__(self):
		return self

	def __exit__(self, *args):
		return False

	def execute(self, sql, params=None):
		q = " ".join(sql.split())
		self._row = None
		if q.startswith("DELETE FROM role_member_assignments"):
			self.rowcount = int(params in self.held)
			self.held.discard(params)
		elif q.startswith("INSERT INTO role_member_assignments"):
			self.rowcount = int(params not in self.held)
			self.held.add(params)
		elif q.startswith("SELECT id, student_number, grade, department FROM student_profiles"):
			self._row = self.existing
		elif re.match(r"SELECT 1 FROM user_memberships .*'pre_member'", q) or "FROM paid_invitations" in q:
			self._row = (1,)
		elif "FROM otp_records" in q:
			self._row = (True, "a@example.com")

	def executemany(self, sql, rows):
		self.logs.extend(rows)

	def fetchone(self):
		return self._row

	def fetchall(self):
		return self.targets


class _Conn:
	def __init__(self, cur):
		self.cur = cur
		self.ended = []

	def __enter__(self):
		return self

	def __exit__(self, *args):
		return False

	def cursor(self):
		return self.cur

	def commit(self):
		self.ended.append("commit")

	def rollback(self):
		self.ended.append("rollback")


def test_apply_changes_only_managed_roles():
	cur = _Cursor(held={("101", "1"), ("999", "1"), ("101", "2")})

	assert apply_role_plans(cur, "1", [department_role_plan("見本学部 B学科")], None) == (["102"], ["101"])
	assert cur.held == {("102", "1"), ("999", "1"), ("101", "2")}


def _save(monkeypatch, cur, department, require_eligibility=False):
	monkeypatch.setattr(student_repository, "_connect", lambda: _Conn(cur))
	return student_repository.upsert_student_profile_and_promote(
		"prof", "1", "1A124001", "見本 太郎", "ミホン タロウ", department, None, "09000000000",
		"a@example.com", [], require_eligibility, sub_user_role_ids=[],
	).role_plans


@pytest.mark.parametrize(("existing_department", "department", "registration", "changed"), [
	pytest.param(None, "見本学部 B学科", False, True, id="first save"),
	pytest.param("見本学部 A学科", "見本学部 B学科", False, True, id="department changed"),
	pytest.param("見本学部 B学科", "見本学部 B学科", True, True, id="registration"),
	pytest.param("見本学部 B学科", "見本学部 B学科", False, False, id="other fields only"),
])
def test_save_syncs_assignment(monkeypatch, existing_department, department, registration, changed):
	existing = existing_department and ("prof", "1A124001", 3, existing_department)
	cur = _Cursor(held={("101", "1")}, existing=existing)

	plans = _save(monkeypatch, cur, department, registration)

	assert plans == ((department_role_plan(department),) if changed else ())
	assert cur.held == ({("102", "1")} if changed else {("101", "1")})


def test_unmapped_department_removes_old_role(monkeypatch):
	cur = _Cursor(held={("101", "1")}, existing=("prof", "1A124001", 3, "見本学部 A学科"))
	_save(monkeypatch, cur, "手入力した学科")
	assert cur.held == set()


# --- Discord ---

class _Discord:
	def __init__(self, roles, fail=()):
		self.roles = roles
		self.fail = fail
		self.calls = []
		self.logs = []

	async def fetch(self, guild_id, user_id, token):
		if self.roles is RuntimeError:
			raise RuntimeError("secret")
		return None if self.roles is None else {"role_ids": self.roles}

	def change(self, kind):
		async def _change(guild_id, user_id, role_id, token):
			if role_id in self.fail:
				raise RuntimeError("secret")
			self.calls.append((kind, role_id))
		return _change

	async def record(self, audit, logs):
		self.logs.extend(log.after for log in logs)


def _patch_discord(monkeypatch, discord):
	monkeypatch.setattr(sync, "fetch_guild_member", discord.fetch)
	monkeypatch.setattr(sync, "add_role_to_member", discord.change("add"))
	monkeypatch.setattr(sync, "remove_role_from_member", discord.change("remove"))
	monkeypatch.setattr(sync, "record_discord_audit_safely", discord.record)


@pytest.mark.asyncio
@pytest.mark.parametrize(("roles", "fail", "calls"), [
	(["101", "999"], (), [("add", "102"), ("remove", "101")]),
	(["102", "999"], (), []),
	(["101"], ("102",), [("remove", "101")]),
	(None, (), []),
	(RuntimeError, (), []),
])
async def test_discord_changes_only_the_difference(monkeypatch, caplog, roles, fail, calls):
	discord = _Discord(roles, fail)
	_patch_discord(monkeypatch, discord)

	await sync.apply_role_plans("g", "t", "1", [department_role_plan("見本学部 B学科")], TEST_AUDIT)

	assert discord.calls == calls
	assert discord.logs == [
		{"added": [r] if kind == "add" else [], "removed": [r] if kind == "remove" else []} for kind, r in calls
	]
	assert "secret" not in caplog.text


@pytest.mark.asyncio
async def test_no_discord_request_without_plans(monkeypatch):
	_patch_discord(monkeypatch, _Discord(RuntimeError))
	await sync.apply_role_plans("g", "t", "1", (), TEST_AUDIT)


# --- 一括反映のスクリプト ---

@pytest.mark.parametrize("apply", [False, True])
def test_script_commits_only_with_apply(monkeypatch, capsys, apply):
	cur = _Cursor(held={("101", "1"), ("102", "2")}, targets=[("1", "見本学部 B学科"), ("2", "見本学部 B学科")])
	conn = _Conn(cur)
	monkeypatch.setattr(script, "_connect", lambda: conn)

	assert script.main(["--details", *(["--apply"] if apply else [])]) == 0

	output = json.loads(capsys.readouterr().out)
	assert (output["profiles"], output["changed_members"]) == (2, 1)
	assert (output["added_by_role"], output["removed_by_role"]) == ({"102": 1}, {"101": 1})
	assert output["details"] == [{"discord_id": "1", "added": ["102"], "removed": ["101"]}]
	assert conn.ended == ["commit" if apply else "rollback"]


def test_script_refuses_without_setting(monkeypatch):
	monkeypatch.delenv("DEPARTMENT_ROLE_IDS")
	monkeypatch.setattr(script, "_connect", lambda: pytest.fail("must not connect"))
	assert script.main([]) == 1
