"""学生プロフィールの内容を Discord のロールに反映する処理のテスト（#351・#352）"""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.api.v1 import roles as roles_api
from app.api.v1 import student as student_api
from app.api.v1.roles import BotRoleControl
from app.core import profile_roles
from app.core.grade import max_grade
from app.core.profile_roles import (
	RolePlan,
	department_role_plan,
	grade_role_key,
	grade_role_plan,
	resolve_roles,
)
from app.db import profile_role_repository, student_repository
from app.db.profile_role_repository import apply_role_plans, remove_grade_roles_from_obog
from app.scripts import sync_profile_roles as script
from app.services import profile_role_sync as sync
from app.services.discord_client import DiscordAPIError
from tests.request_factory import TEST_AUDIT

REAL_ROLE_NAMES = profile_roles.DEPARTMENT_ROLE_NAMES
ROLE_NAMES = {"見本学部": "見本", "見本学部 A学科": "見本A", "別学部 C学科": "別C"}
# 「学部学科」カテゴリのロール。900 は対応にない
CATEGORY_ROLES = [("101", "見本A"), ("102", "見本"), ("103", "別C"), ("900", "対応にないロール")]
# 「学年」カテゴリのロール。901 は対応にない
GRADE_CATEGORY_ROLES = [
	("201", "B1"), ("202", "B2"), ("203", "B3"), ("204", "B4"), ("210", "院生"), ("211", "M1"), ("212", "M2"), ("901", "対応にないロール"),
]
MANAGED = frozenset({"101", "102", "103"})


@pytest.fixture(autouse=True)
def role_names(monkeypatch):
	monkeypatch.setattr(profile_roles, "DEPARTMENT_ROLE_NAMES", ROLE_NAMES)
	monkeypatch.setattr(profile_role_repository, "DEPARTMENT_ROLE_NAMES", ROLE_NAMES)


@pytest.fixture(autouse=True)
def bot_control(monkeypatch):
	"""一括反映のスクリプトで、Bot が操作できるロールの判定を差し替える関数"""
	def _set(control):
		monkeypatch.setattr(script, "fetch_bot_role_control", AsyncMock(return_value=control))

	_set(BotRoleControl(frozenset(), frozenset(), 0))
	return _set


def _plan(department, category_roles=CATEGORY_ROLES, unmanageable=frozenset()):
	return department_role_plan(
		department, resolve_roles("学部学科", ROLE_NAMES.values(), category_roles, frozenset(unmanageable)),
	)


# --- 対応表 ---

@pytest.mark.parametrize(("department", "desired"), [
	pytest.param("見本学部 A学科", {"101"}, id="department row first"),
	pytest.param(" 見本学部　A学科 ", {"101"}, id="other spaces"),
	pytest.param("見本学部 B学科", {"102"}, id="fall back to faculty row"),
	pytest.param("見本学部", {"102"}, id="faculty only"),
	pytest.param("別学部 D学科", set(), id="no faculty row"),
	pytest.param("手入力した学科", set(), id="not in table"),
	pytest.param("", set(), id="blank"),
])
def test_department_plan(department, desired):
	assert _plan(department) == RolePlan(MANAGED, frozenset(desired))


@pytest.mark.parametrize(("category_roles", "message"), [
	pytest.param([("101", "改名したロール"), *CATEGORY_ROLES[1:]], "missing: ['見本A'], duplicated: []", id="missing"),
	pytest.param([*CATEGORY_ROLES, ("104", "見本A")], "missing: [], duplicated: ['見本A']", id="duplicated"),
])
def test_unresolved_role_name_changes_nothing(caplog, category_roles, message):
	assert _plan("見本学部 A学科", category_roles) is None
	assert message in caplog.text
	# ほかの学部学科の人では、1 つに決まらないロールには触れない
	assert _plan("見本学部 B学科", category_roles) == RolePlan(frozenset({"102", "103"}), frozenset({"102"}))


def test_no_plan_without_roles_in_category():
	assert _plan("手入力した学科", []) is None


def test_department_table_covers_departments():
	"""画面の学部の学科と研究科の専攻は、すべて対応表から引ける（ロールがまだない学環は対象外）"""
	source = (Path(__file__).resolve().parents[2] / "frontend/src/lib/validation.ts").read_text(encoding="utf-8")
	names = re.findall(r'^  "([^"]+)",', source.split("ALL_DEPARTMENTS = [")[1].split("];")[0], re.M)
	targets = [name for name in names if name.split()[0].endswith(("学部", "研究科"))]
	assert targets
	table = REAL_ROLE_NAMES
	assert [n for n in targets if n not in table and n.split()[0] not in table] == []
	# 使われない行（学科名の書き間違いなど）がない
	assert [key for key in table if not any(key in (n, n.split()[0]) for n in targets)] == []


@pytest.mark.parametrize(("department", "role_name"), [
	("理工学研究科 理工学専攻（電気電子工学コース）", "理工院-電気電子"),
	("理工学研究科 理工学専攻（知能情報コース）", "理工院-知能情報"),
	("国際マネジメント研究科 国際マネジメント専攻（MBA）", "国際マネジメント研究科"),
	("法務研究科", "法務研究科"),
	("理工学部 電気電子工学科", "理工-電気電子"),
])
def test_graduate_school_role_names(monkeypatch, department, role_name):
	"""大学院のロールは学部のロールと分ける"""
	monkeypatch.setattr(profile_roles, "DEPARTMENT_ROLE_NAMES", REAL_ROLE_NAMES)
	assert profile_roles.department_role_name(department) == role_name


def test_graduate_role_replaces_undergraduate_role(monkeypatch):
	"""大学院のロールがあれば学部のロールと入れ替え、まだなければ今のロールを変えない"""
	monkeypatch.setattr(profile_roles, "DEPARTMENT_ROLE_NAMES", REAL_ROLE_NAMES)
	department = "理工学研究科 理工学専攻（知能情報コース）"
	undergraduate, graduate = ("1", "理工-情報テクノロジー"), ("2", "理工院-知能情報")

	def plan(category_roles):
		return department_role_plan(department, resolve_roles("学部学科", REAL_ROLE_NAMES.values(), category_roles))

	assert plan([undergraduate, graduate]) == RolePlan(frozenset({"1", "2"}), frozenset({"2"}))
	assert plan([undergraduate]) is None


# --- Bot が操作できないロール（#418） ---

def test_unmanageable_role_is_excluded_from_plan(caplog):
	# 付けるロールを操作できないときは、古いロールも外さないよう、何も変えない
	assert _plan("見本学部 A学科", unmanageable={"101"}) is None
	assert "cannot manage in category 学部学科 are not changed: 101 " in caplog.text
	# ほかの学部学科の人では、操作できないロールにだけ触れない
	assert _plan("見本学部 B学科", unmanageable={"101"}) == RolePlan(frozenset({"102", "103"}), frozenset({"102"}))


def test_unmanageable_role_outside_the_table_is_not_logged(caplog):
	assert _plan("見本学部", unmanageable={"900", "999"}) == RolePlan(MANAGED, frozenset({"102"}))
	assert "cannot manage" not in caplog.text


# --- DB の割当 ---

class _Cursor:
	"""role_member_assignments と監査ログだけを持つ擬似カーソル"""

	def __init__(
		self, held=(), existing=None, targets=(), types=(), category_roles=CATEGORY_ROLES, grade_roles=(),
	):
		self.held = set(held)
		self.category_roles = {"学部学科": category_roles, "学年": list(grade_roles)}
		self.existing = existing
		self.targets = list(targets)
		self.types = [(m_type,) for m_type in types]
		self.logs = []
		self.rowcount = 0
		self._row = None
		self._rows = []

	def __enter__(self):
		return self

	def __exit__(self, *args):
		return False

	def execute(self, sql, params=None):
		q = " ".join(sql.split())
		self._row = None
		self._rows = self.types if q.startswith("SELECT membership_type") else []
		if q.startswith("DELETE FROM role_member_assignments"):
			self.rowcount = int(params in self.held)
			self.held.discard(params)
		elif q.startswith("INSERT INTO role_member_assignments"):
			self.rowcount = int(params not in self.held)
			self.held.add(params)
		elif "FROM role_manifests r JOIN role_categories c" in q:
			self._rows = self.category_roles[params[0]]
		elif "FROM student_profiles p" in q:
			self._rows = self.targets
		elif q.startswith("SELECT id, student_number, grade, department FROM student_profiles"):
			self._row = self.existing
		elif re.match(r"SELECT 1 FROM user_memberships .*'pre_member'", q) or "FROM payments" in q:
			self._row = (1,)
		elif "FROM otp_records" in q:
			self._row = (True, "a@example.com")

	def executemany(self, sql, rows):
		self.logs.extend(rows)

	def fetchone(self):
		return self._row

	def fetchall(self):
		return self._rows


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

	assert apply_role_plans(cur, "1", [_plan("見本学部 B学科")], None) == (["102"], ["101"])
	assert cur.held == {("102", "1"), ("999", "1"), ("101", "2")}


def _save(monkeypatch, cur, department, require_eligibility=False, **kwargs):
	monkeypatch.setattr(student_repository, "_connect", lambda: _Conn(cur))
	return student_repository.upsert_student_profile_and_promote(
		"prof", "1", "1A124001", "見本 太郎", "ミホン タロウ", department, None, "09000000000",
		"a@example.com", [], require_eligibility, sub_user_role_ids=[], **kwargs,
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

	assert plans == ((_plan(department),) if changed else ())
	assert cur.held == ({("102", "1")} if changed else {("101", "1")})


def test_unmapped_department_removes_old_role(monkeypatch):
	cur = _Cursor(held={("101", "1")}, existing=("prof", "1A124001", 3, "見本学部 A学科"))
	_save(monkeypatch, cur, "手入力した学科")
	assert cur.held == set()


def test_save_keeps_old_role_when_new_role_is_not_found(monkeypatch):
	cur = _Cursor(
		held={("101", "1")}, existing=("prof", "1A124001", 3, "見本学部 A学科"), category_roles=[("101", "見本A")],
	)
	assert _save(monkeypatch, cur, "見本学部 B学科") == ()
	assert cur.held == {("101", "1")}


@pytest.mark.parametrize(("unmanageable", "held"), [
	pytest.param({"102", "202"}, {("101", "1"), ("201", "1")}, id="new roles"),
	pytest.param({"101", "201"}, {("101", "1"), ("102", "1"), ("201", "1"), ("202", "1")}, id="old roles"),
	pytest.param({"102"}, {("101", "1"), ("202", "1")}, id="department only"),
])
def test_save_does_not_touch_unmanageable_roles(monkeypatch, unmanageable, held):
	cur = _Cursor(
		held={("101", "1"), ("201", "1")}, existing=("prof", "1A124001", 1, "見本学部 A学科"), types=["member"],
		grade_roles=GRADE_CATEGORY_ROLES,
	)

	plans = _save(
		monkeypatch, cur, "見本学部 B学科", grade=2, grade_specified=True, unmanageable_role_ids=frozenset(unmanageable),
	)

	assert cur.held == held
	# Discord にも反映しようとしない
	assert not any(plan.managed & unmanageable for plan in plans)


@pytest.mark.asyncio
@pytest.mark.parametrize(("control", "expected"), [
	pytest.param(BotRoleControl(frozenset({"101"}), frozenset(), 0), frozenset({"101"}), id="determined"),
	# 特定できなくても、除くロールなしで保存を続ける
	pytest.param(None, frozenset(), id="unknown"),
])
async def test_api_passes_unmanageable_roles(monkeypatch, caplog, control, expected):
	called = {}

	def _upsert(**kwargs):
		called.update(kwargs)
		return student_repository.PromotionResult("prof", False, 3)

	monkeypatch.setattr(roles_api, "fetch_bot_role_control", AsyncMock(return_value=control))
	monkeypatch.setattr(student_api.student_repository, "upsert_student_profile_and_promote", _upsert)

	await student_api.create_student_profile(
		student_api.StudentProfileRequest(
			student_number="1A124001", name="見本 太郎", furigana="ミホン タロウ", department="見本学部", phone="09000000000",
		),
		principal={"discord_id": "1", "app_role": "member"}, audit=TEST_AUDIT,
	)

	assert called["unmanageable_role_ids"] == expected
	assert ("could not be determined" in caplog.text) == (control is None)


# --- Discord ---

class _Discord:
	def __init__(self, roles, fail=(), patch_status=None):
		self.roles = roles
		self.fail = fail
		self.patch_status = patch_status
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

	async def set_roles(self, guild_id, user_id, role_ids, token):
		self.calls.append(("set", role_ids))
		if self.patch_status is not None:
			raise DiscordAPIError("secret", self.patch_status)

	async def record(self, audit, logs):
		self.logs.extend(log.after for log in logs)


def _patch_discord(monkeypatch, discord):
	monkeypatch.setattr(sync, "fetch_guild_member", discord.fetch)
	monkeypatch.setattr(sync, "add_role_to_member", discord.change("add"))
	monkeypatch.setattr(sync, "remove_role_from_member", discord.change("remove"))
	monkeypatch.setattr(sync, "set_member_roles", discord.set_roles)
	monkeypatch.setattr(sync, "record_discord_audit_safely", discord.record)


@pytest.mark.asyncio
@pytest.mark.parametrize(("roles", "calls", "logs"), [
	# 2 件の変更は 1 回にまとめ、対応にないロール（999）は残す
	(["101", "999"], [("set", ["102", "999"])], [{"added": ["102"], "removed": ["101"]}]),
	# 1 件だけなら、ほかのロールに触れない
	(["999"], [("add", "102")], [{"added": ["102"], "removed": []}]),
	(["101", "102"], [("remove", "101")], [{"added": [], "removed": ["101"]}]),
	(["102", "999"], [], []),
	(None, [], []),
	(RuntimeError, [], []),
])
async def test_discord_changes_only_the_difference(monkeypatch, caplog, roles, calls, logs):
	discord = _Discord(roles)
	_patch_discord(monkeypatch, discord)

	await sync.apply_role_plans("g", "t", "1", [_plan("見本学部 B学科")], TEST_AUDIT)

	assert discord.calls == calls
	assert discord.logs == logs
	assert "secret" not in caplog.text


@pytest.mark.asyncio
async def test_member_roles_are_set_together_with_profile_roles(monkeypatch):
	"""入会時は、会員ロールと学部学科・学年のロールを 1 回で設定する（#177）"""
	discord = _Discord(["999"])
	_patch_discord(monkeypatch, discord)
	grade = RolePlan(frozenset({"201", "202"}), frozenset({"201"}))

	await sync.apply_role_plans("g", "t", "1", [_plan("見本学部 B学科"), grade], TEST_AUDIT, add_role_ids=["11"])

	assert discord.calls == [("set", ["102", "11", "201", "999"])]
	assert discord.logs == [{"added": ["102", "11", "201"], "removed": []}]


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "retried"), [(400, True), (403, True), (404, True), (429, False), (500, False)])
async def test_roles_are_changed_one_by_one_when_the_batch_is_rejected(monkeypatch, caplog, status, retried):
	"""操作できないロールが混ざって PATCH が拒否されても、会員ロールは付ける。429 と 5xx では、続けて送らない"""
	discord = _Discord(["101"], fail=("102",), patch_status=status)
	_patch_discord(monkeypatch, discord)

	await sync.apply_role_plans("g", "t", "1", [_plan("見本学部 B学科")], TEST_AUDIT, add_role_ids=["11"])

	assert discord.calls == [("set", ["102", "11"]), *([("add", "11"), ("remove", "101")] if retried else [])]
	assert discord.logs == ([{"added": ["11"], "removed": []}, {"added": [], "removed": ["101"]}] if retried else [])
	assert "secret" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("has_plan", [True, False])
async def test_member_role_is_added_without_current_roles(monkeypatch, has_plan):
	"""今のロールを取得できないときと、取得しても回数が減らないときは、会員ロールだけを PUT で付ける"""
	discord = _Discord(RuntimeError)
	_patch_discord(monkeypatch, discord)
	plans = [_plan("見本学部 B学科")] if has_plan else []

	await sync.apply_role_plans("g", "t", "1", plans, TEST_AUDIT, add_role_ids=["11"])

	assert discord.calls == [("add", "11")]


@pytest.mark.asyncio
@pytest.mark.parametrize(("department", "calls"), [
	# 付けるロールがまだ Discord にない間は、古いロールも外さない
	pytest.param("見本学部 A学科", [("add", "201")], id="desired role is a draft"),
	# 仮 ID のロールは、ほかのロールの付け外しに影響しない
	pytest.param("別学部 C学科", [("set", ["103", "201"])], id="other role is a draft"),
])
async def test_discord_waits_for_push_of_draft_role(monkeypatch, department, calls):
	discord = _Discord(["102"])
	_patch_discord(monkeypatch, discord)
	other = RolePlan(frozenset({"201", "202"}), frozenset({"201"}))

	await sync.apply_role_plans(
		"g", "t", "1", [_plan(department, [("draft-1", "見本A"), *CATEGORY_ROLES[1:]]), other], TEST_AUDIT,
	)

	# 別の種類のロールは、そのまま反映する
	assert discord.calls == calls


@pytest.mark.asyncio
async def test_no_discord_request_without_plans(monkeypatch):
	_patch_discord(monkeypatch, _Discord(RuntimeError))
	await sync.apply_role_plans("g", "t", "1", (), TEST_AUDIT)


# --- 一括反映のスクリプト ---

@pytest.mark.parametrize("apply", [False, True])
def test_script_commits_only_with_apply(monkeypatch, capsys, apply):
	cur = _Cursor(held={("101", "1"), ("102", "2")}, targets=[
		("1", "見本学部 B学科", "1A124001", 3, False), ("2", "見本学部 B学科", "1A124001", 3, False),
	])
	conn = _Conn(cur)
	monkeypatch.setattr(script, "_connect", lambda: conn)

	assert script.main(["--details", *(["--apply"] if apply else [])]) == 0

	output = json.loads(capsys.readouterr().out)
	assert (output["profiles"], output["changed_members"]) == (2, 1)
	assert (output["added_by_role"], output["removed_by_role"]) == ({"102": 1}, {"101": 1})
	assert output["details"] == [{"discord_id": "1", "added": ["102"], "removed": ["101"]}]
	assert conn.ended == ["commit" if apply else "rollback"]


def test_script_reports_unresolved_role_names(monkeypatch, capsys):
	cur = _Cursor(
		held={("101", "1")}, category_roles=[("101", "見本A")],
		targets=[("1", "見本学部 B学科", "1A124001", 2, False), ("2", "見本学部 A学科", "1A124001", 2, False)],
	)
	monkeypatch.setattr(script, "_connect", lambda: _Conn(cur))

	assert script.main(["--apply"]) == 0

	output = json.loads(capsys.readouterr().out)
	assert output["unresolved_role_names"] == ["別C", "見本", "B1", "B2", "B3", "B4", "M1", "M2", "院生"]
	assert (output["skipped_members"], output["added_by_role"], output["removed_by_role"]) == (1, {"101": 1}, {})
	assert cur.held == {("101", "1"), ("101", "2")}


@pytest.mark.parametrize(("unmanageable", "roles", "skipped", "held"), [
	pytest.param({"102", "999"}, {"見本": "102"}, 1, {("101", "1"), ("101", "2")}, id="one role"),
	# すべて操作できなくても、除いたロールを出力する
	pytest.param(MANAGED, {"別C": "103", "見本": "102", "見本A": "101"}, 2, {("101", "1")}, id="all roles"),
])
def test_script_reports_unmanageable_roles(monkeypatch, capsys, bot_control, unmanageable, roles, skipped, held):
	bot_control(BotRoleControl(frozenset(unmanageable), frozenset(), 0))
	cur = _Cursor(held={("101", "1")}, targets=[
		("1", "見本学部 B学科", "1A124001", 2, False), ("2", "見本学部 A学科", "1A124001", 2, False),
	])
	monkeypatch.setattr(script, "_connect", lambda: _Conn(cur))

	assert script.main(["--apply"]) == 0

	output = json.loads(capsys.readouterr().out)
	assert (output["unmanageable_roles"], output["skipped_members"]) == (roles, skipped)
	assert cur.held == held


def test_script_stops_when_manageable_roles_are_unknown(monkeypatch, capsys, bot_control):
	bot_control(None)
	monkeypatch.setattr(script, "_connect", lambda: pytest.fail("must not connect"))
	assert script.main(["--apply"]) == 1
	assert "could not be determined" in capsys.readouterr().err


def test_script_refuses_without_roles(monkeypatch):
	conn = _Conn(_Cursor(category_roles=[]))
	monkeypatch.setattr(script, "_connect", lambda: conn)
	assert script.main(["--apply"]) == 1
	assert conn.ended == []


# --- 学年（#352） ---

GRADE_MANAGED = frozenset({"201", "202", "203", "204", "210", "211", "212"})


def _grade_plan(student_number, grade, category_roles=GRADE_CATEGORY_ROLES, **kwargs):
	names = {name for role_names in profile_roles.GRADE_ROLE_NAMES.values() for name in role_names}
	return grade_role_plan(student_number, grade, resolve_roles("学年", names, category_roles), **kwargs)


@pytest.mark.parametrize(("student_number", "grade", "key"), [
	("1A124001", 3, "B3"), (" 3A124001", 1, "M1"), ("4A124001", 2, "D2"),
	("1A124001", None, None), ("A1234567", 2, None), ("S1124001", 1, None), ("", 1, None),
	# 7 桁の番号では、先頭の文字から課程が分からない
	("3123456", 3, None), ("3123456", 1, None), ("1123456", 2, None),
])
def test_grade_role_key(student_number, grade, key):
	assert grade_role_key(student_number, grade) == key


def test_grade_table_covers_all_grades():
	keys = {f"{prefix}{grade}" for first, prefix in (("1", "B"), ("3", "M"), ("4", "D")) for grade in range(1, max_grade(f"{first}A124001") + 1)}
	assert set(profile_roles.GRADE_ROLE_NAMES) == keys


@pytest.mark.parametrize(("student_number", "grade", "obog", "desired"), [
	("1A124001", 2, False, {"202"}), ("3A124001", 2, False, {"212"}), ("4A124001", 1, False, {"210"}),
	("1A124001", 2, True, set()), ("1A124001", None, True, set()), ("3123456", 3, True, set()),
])
def test_grade_plan(student_number, grade, obog, desired):
	assert _grade_plan(student_number, grade, is_obog=obog) == RolePlan(GRADE_MANAGED, frozenset(desired))


@pytest.mark.parametrize(("student_number", "grade"), [("1A124001", None), ("3123456", 3)])
def test_unknown_grade_changes_nothing(student_number, grade):
	assert _grade_plan(student_number, grade) is None


@pytest.mark.parametrize(("category_roles", "message"), [
	pytest.param([r for r in GRADE_CATEGORY_ROLES if r[1] != "M2"], "missing: ['M2'], duplicated: []", id="missing"),
	pytest.param([*GRADE_CATEGORY_ROLES, ("213", "M2")], "missing: [], duplicated: ['M2']", id="duplicated"),
])
def test_unresolved_grade_role_changes_nothing(caplog, category_roles, message):
	assert _grade_plan("3A124001", 2, category_roles) is None
	assert message in caplog.text
	assert _grade_plan("3A124001", 1, category_roles) == RolePlan(GRADE_MANAGED - {"212"}, frozenset({"211"}))


def test_partly_unresolved_grade_roles_change_nothing(monkeypatch):
	# 付けるロールの一部（M1）だけが見つかっても、何も変えない
	monkeypatch.setitem(profile_roles.GRADE_ROLE_NAMES, "M2", ("M1", "M2"))
	assert _grade_plan("3A124001", 2, [r for r in GRADE_CATEGORY_ROLES if r[1] != "M2"]) is None


def test_no_grade_plan_without_roles_in_category():
	assert _grade_plan("1A124001", 2, []) is None
	assert _grade_plan("1A124001", 2, [], is_obog=True) is None


def _save_grade(monkeypatch, cur, grade, student_number="1A124001"):
	monkeypatch.setattr(student_repository, "_connect", lambda: _Conn(cur))
	student_repository.upsert_student_profile_and_promote(
		"prof", "1", student_number, "見本 太郎", "ミホン タロウ", "見本学部 A学科", None, "09000000000",
		"a@example.com", [], False, sub_user_role_ids=[], grade=grade, grade_specified=True,
	)
	return {role_id for role_id, _ in cur.held}


@pytest.mark.parametrize(("types", "number", "grade", "held"), [
	pytest.param(["member"], "1A124001", 2, {"202", "999"}, id="grade changed"),
	pytest.param(["member"], "3A124001", 1, {"211", "999"}, id="course changed"),
	pytest.param(["member"], "1A124001", None, {"201", "999"}, id="blank keeps the role"),
	pytest.param(["member"], "3123456", 3, {"201", "999"}, id="unknown course keeps the role"),
	pytest.param(["obog"], "1A124001", 2, {"999"}, id="obog"),
	pytest.param(["obog"], "1A124001", None, {"999"}, id="obog with blank grade"),
	pytest.param(["obog"], "3123456", 1, {"999"}, id="obog with unknown course"),
	pytest.param(["member", "obog"], "1A124001", 2, {"202", "999"}, id="member and obog"),
])
def test_save_syncs_grade_role(monkeypatch, types, number, grade, held):
	cur = _Cursor(
		held={("201", "1"), ("999", "1")}, existing=("prof", "1A124001", 1, "見本学部 A学科"), types=types,
		grade_roles=GRADE_CATEGORY_ROLES,
	)
	assert _save_grade(monkeypatch, cur, grade, number) == held


def test_same_grade_keeps_role_changed_by_admin(monkeypatch):
	cur = _Cursor(
		held={("202", "1")}, existing=("prof", "1A124001", 1, "見本学部 A学科"), types=["member"],
		grade_roles=GRADE_CATEGORY_ROLES,
	)
	assert _save_grade(monkeypatch, cur, 1) == {"202"}


def test_master_loses_old_graduate_role(monkeypatch):
	# 「院生」は博士の対応に残るため、修士の人からは外れる
	cur = _Cursor(
		held={("210", "1")}, existing=("prof", "3A124001", 1, "見本学部 A学科"), types=["member"],
		grade_roles=GRADE_CATEGORY_ROLES,
	)
	assert _save_grade(monkeypatch, cur, 2, "3A124001") == {"212"}


@pytest.mark.parametrize(("types", "unmanageable", "held"), [
	(["obog"], set(), {("999", "1")}),
	(["member", "obog"], set(), {("999", "1"), ("201", "1"), ("202", "1")}),
	# Bot が操作できないロールは、Discord から外れないため割当も残す（#418）
	(["obog"], {"201"}, {("999", "1"), ("201", "1")}),
])
def test_grade_roles_are_removed_from_new_obog(types, unmanageable, held):
	cur = _Cursor(held={("201", "1"), ("202", "1"), ("999", "1")}, types=types, grade_roles=GRADE_CATEGORY_ROLES)
	remove_grade_roles_from_obog(cur, ["1"], None, frozenset(unmanageable))
	assert cur.held == held


def test_script_handles_grade_without_department_roles(monkeypatch, capsys):
	cur = _Cursor(held={("201", "1"), ("201", "2"), ("201", "3")}, targets=[
		("1", "", "1A124001", 2, False), ("2", "", "1A124001", None, True), ("3", "", "1A124001", None, False),
	], category_roles=[], grade_roles=GRADE_CATEGORY_ROLES)
	monkeypatch.setattr(script, "_connect", lambda: _Conn(cur))

	assert script.main([]) == 0
	assert cur.held == {("202", "1"), ("201", "3")}
	assert json.loads(capsys.readouterr().out)["changed_members"] == 2
