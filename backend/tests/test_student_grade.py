"""学生番号からの学年の計算と、プロフィール保存時の学年の扱いのテスト（#350）"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import student as student_api
from app.core.exceptions import StudentEmailNotVerifiedError, StudentNumberBeforeEntranceError, StudentNumberTakenError
from app.core import grade as grade_module
from app.core.auth import get_current_principal
from app.core.grade import academic_year, calculate_grade, is_before_entrance, max_grade
from app.db import student_repository
from app.db.student_repository import PromotionResult
from app.scripts import set_student_grades
from tests.fake_role_db import is_people_sql
from tests.request_factory import TEST_AUDIT

# 2026 年度（日本時間の 2026-12-01）
NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.mark.parametrize(("student_number", "expected"), [
	("1A126001", 1), ("1a123001", 4), (" 1A124001 ", 3),
	("3A126001", 1), ("3A125001", 2), ("4A124001", 3),
	# 課程の学年の範囲外（留年・未来の入学年度）
	("1A122001", None), ("3A124001", None), ("4A123001", None), ("1A127001", None),
	# 課程か入学年度が分からない番号
	("A1234567", None), ("1234567", None), ("2A126001", None), ("S1260010", None), ("1A1X6001", None), ("1A1２６001", None), ("", None),
])
def test_calculate_grade(student_number, expected):
	assert calculate_grade(student_number, NOW) == expected


@pytest.mark.parametrize(("now", "expected"), [
	(datetime(2027, 3, 31, 14, 59, tzinfo=timezone.utc), 2026),
	(datetime(2027, 3, 31, 15, 0, tzinfo=timezone.utc), 2027),  # 日本時間で 4 月 1 日
])
def test_academic_year_starts_in_april_in_japan(now, expected):
	assert academic_year(now) == expected


@pytest.mark.parametrize(("now", "expected"), [
	(datetime(2027, 3, 31, 14, 59, tzinfo=timezone.utc), True),
	(datetime(2027, 3, 31, 15, 0, tzinfo=timezone.utc), False),  # 日本時間で 4 月 1 日
])
def test_is_before_entrance(monkeypatch, now, expected):
	monkeypatch.setattr(grade_module, "academic_year", academic_year)  # 年度の固定（fixed_year）を外す
	assert is_before_entrance("3A127001", now) is expected
	# 入学年度が過ぎた番号と、入学年度が分からない番号
	assert [is_before_entrance(n, now) for n in ("3A126001", "A1234567", "S1270010", "")] == [False] * 4


def test_max_grade():
	assert [max_grade(n) for n in ("1A126001", "3A126001", "4A126001", "A1234567", "1234567")] == [4, 2, 3, 4, 4]


# --- 保存 ---

class _Cursor:
	def __init__(self, conn):
		self._conn = conn
		self._row = None
		self.rowcount = 0

	def __enter__(self):
		return self

	def __exit__(self, *args):
		return False

	def execute(self, sql, params=None):
		q = " ".join(sql.split())
		self._row = None
		if is_people_sql(q):
			return
		if q.startswith("SELECT id, student_number, grade, department FROM student_profiles"):
			self._row = self._conn.existing and (*self._conn.existing, "見本学部")
		elif q.startswith("SELECT 1 FROM user_memberships") and "'pre_member'" in q:
			self._row = (1,)
		elif "FROM payments" in q:
			self._row = (1,)
		elif q.startswith("SELECT 1 FROM student_profiles p JOIN user_memberships m"):
			assert "m.membership_type = 'member'" in q and "p.email_aoyama IS DISTINCT FROM %s" in q
			self._row = (1,) if self._conn.changes_email else None
		elif "FROM email_verifications" in q:
			self._row = self._conn.otp
		elif q.startswith("UPDATE student_profiles"):
			assert "email_aoyama = %s, grade = %s," in q
			self._conn.verified = params[-3]
			self._conn.saved = params[7]
		elif q.startswith("INSERT INTO student_profiles"):
			self._conn.saved = params[9]

	def fetchone(self):
		return self._row

	def fetchall(self):
		return []


class _Conn:
	def __init__(self, existing):
		self.existing = existing
		self.saved = "not saved"
		self.changes_email = False
		self.otp = (True, "a@example.com")
		self.verified = None

	def __enter__(self):
		return self

	def __exit__(self, *args):
		return False

	def cursor(self):
		return _Cursor(self)

	def commit(self):
		pass


@pytest.fixture(autouse=True)
def fixed_year(monkeypatch):
	monkeypatch.setattr(grade_module, "academic_year", lambda now=None: 2026)


def _save(monkeypatch, existing, student_number="1A124001", require_eligibility=False, **kwargs):
	conn = _Conn(existing)
	monkeypatch.setattr(student_repository, "_connect", lambda: conn)
	result = student_repository.upsert_student_profile_and_promote(
		"prof_new", "discord-1", student_number, "見本 太郎", "ミホン タロウ", "見本学部", None, "09000000000",
		"a@example.com", [], require_eligibility, sub_user_role_ids=[], **kwargs,
	)
	assert result.grade == conn.saved
	return conn.saved


@pytest.mark.parametrize(("existing", "kwargs", "expected"), [
	pytest.param(None, {}, 3, id="first save"),
	pytest.param(("p", "1A124001", 2), {}, 2, id="keep corrected grade"),
	pytest.param(("p", "1a124001", 2), {}, 2, id="same number in lower case"),
	pytest.param(("p", "1A124001", None), {}, None, id="keep blank"),
	pytest.param(("p", "1A126001", 1), {}, 3, id="number changed"),
	pytest.param(("p", "1A124001", 3), {"grade": 2, "grade_specified": True}, 2, id="corrected"),
	pytest.param(("p", "1A124001", 3), {"grade": None, "grade_specified": True}, None, id="cleared"),
	pytest.param(("p", "1A126001", 1), {"grade": 4, "grade_specified": True}, 4, id="number changed and corrected"),
	pytest.param(("p", "1A124001", 2), {"require_eligibility": True}, 3, id="registration"),
])
def test_grade_on_save(monkeypatch, existing, kwargs, expected):
	assert _save(monkeypatch, existing, **kwargs) == expected


@pytest.mark.parametrize("otp", [None, (False, "a@example.com"), (True, "old@example.com")])
def test_member_changing_number_needs_new_email_verified(monkeypatch, otp):
	"""会員が別の学生番号に変えるときは、新しい大学メールの認証を必須にする（#359）"""
	conn = _Conn(("p", "1A123001", 4))
	conn.changes_email, conn.otp = True, otp
	monkeypatch.setattr(student_repository, "_connect", lambda: conn)
	args = ("prof_new", "discord-1", "3A126001", "見本 太郎", "ミホン タロウ", "見本学部", None, "09000000000", "a@example.com", [], False)
	with pytest.raises(StudentEmailNotVerifiedError):
		student_repository.upsert_student_profile_and_promote(*args, sub_user_role_ids=[])
	assert conn.saved == "not saved"

	conn.otp = (True, "a@example.com")
	result = student_repository.upsert_student_profile_and_promote(*args, sub_user_role_ids=[])
	assert (result.grade, conn.verified) == (1, True)


@pytest.mark.parametrize("kwargs", [{}, {"grade": 1, "grade_specified": True}])
def test_rejects_changing_to_number_before_entrance(monkeypatch, kwargs):
	"""入学年度が始まる前の学生番号には変えられない。認証コードの確認より先に知らせる（#359）"""
	conn = _Conn(("p", "1A123001", 4))
	conn.changes_email, conn.otp = True, None
	monkeypatch.setattr(student_repository, "_connect", lambda: conn)
	with pytest.raises(StudentNumberBeforeEntranceError):
		student_repository.upsert_student_profile_and_promote(
			"prof_new", "discord-1", "3A127001", "見本 太郎", "ミホン タロウ", "見本学部", None, "09000000000",
			"a@example.com", [], False, sub_user_role_ids=[], **kwargs,
		)
	assert conn.saved == "not saved"


def test_number_before_entrance_is_allowed_unless_changed(monkeypatch):
	"""保存済みの番号のままの更新と、新規入会は止めない"""
	assert _save(monkeypatch, ("p", "1A127001", None), "1a127001") is None
	assert _save(monkeypatch, None, "1A127001", require_eligibility=True) is None


def test_other_changes_do_not_need_verification(monkeypatch):
	conn = _Conn(("p", "1a123001", 4))
	conn.changes_email, conn.otp = True, None
	monkeypatch.setattr(student_repository, "_connect", lambda: conn)
	student_repository.upsert_student_profile_and_promote(
		"prof_new", "discord-1", "1A123001", "見本 太郎", "ミホン タロウ", "見本学部", None, "09000000000",
		"a@example.com", [], False, sub_user_role_ids=[],
	)
	assert (conn.saved, conn.verified) == (4, False)


# --- API ---

def _body(**kwargs):
	return {
		"student_number": "1A124001", "name": "見本 太郎", "furigana": "ミホン タロウ",
		"department": "見本学部", "phone": "09000000000", **kwargs,
	}


@pytest.mark.parametrize(("number", "grade"), [("1A124001", 0), ("1A124001", 5), ("3A124001", 3), ("4A124001", 4)])
def test_rejects_grade_out_of_course(monkeypatch, number, grade):
	monkeypatch.setattr(
		student_api.student_repository, "upsert_student_profile_and_promote", lambda **kwargs: pytest.fail("must not save"),
	)
	monkeypatch.setitem(
		main.app.dependency_overrides, get_current_principal, lambda: {"sub": "sub-1", "discord_id": "1", "app_role": "member"},
	)
	body = _body(student_number=number, grade=grade)

	res = TestClient(main.app).post("/api/v1/student/profile", json=body)

	assert res.status_code == 422
	# エラーの応答に、送った個人情報を入れない（docs/logging-and-errors.md）
	assert not [key for key in ("student_number", "name", "furigana", "phone") if body[key] in res.text]


@pytest.mark.asyncio
@pytest.mark.parametrize(("extra", "expected"), [
	({}, (None, False)), ({"grade": None}, (None, True)), ({"grade": 2}, (2, True)),
])
async def test_api_passes_whether_grade_is_specified(monkeypatch, extra, expected):
	called = {}

	def _upsert(**kwargs):
		called.update(kwargs)
		return PromotionResult("prof", False, 2)

	monkeypatch.setattr(student_api.student_repository, "upsert_student_profile_and_promote", _upsert)

	res = await student_api.create_student_profile(
		student_api.StudentProfileRequest(**_body(**extra)),
		principal={"discord_id": "discord-1", "app_role": "member"}, audit=TEST_AUDIT,
	)

	assert (called["grade"], called["grade_specified"]) == expected
	assert res.grade == 2


@pytest.mark.parametrize(("error", "code"), [(StudentNumberBeforeEntranceError, None), (StudentNumberTakenError, "student_number_taken")])
def test_api_returns_409(monkeypatch, error, code):
	"""同じ 409 でも、画面は code で理由を見分ける（#366）"""
	def _upsert(**kwargs):
		raise error()

	monkeypatch.setattr(student_api.student_repository, "upsert_student_profile_and_promote", _upsert)
	monkeypatch.setitem(
		main.app.dependency_overrides, get_current_principal, lambda: {"sub": "sub-1", "discord_id": "1", "app_role": "member"},
	)

	res = TestClient(main.app).post("/api/v1/student/profile", json=_body(student_number="3A127001"))

	assert res.status_code == 409
	detail = res.json()["detail"]
	assert (detail.get("code") if isinstance(detail, dict) else None) == code
	assert "3A127001" not in res.text


@pytest.mark.asyncio
async def test_get_profile_returns_grade(monkeypatch):
	profile = {**_body(), "gender": None, "email_aoyama": "a@example.com", "grade": 3}
	monkeypatch.setattr(student_api, "_get_student_profile", lambda discord_id: profile)

	assert (await student_api.get_student_profile(principal={"discord_id": "discord-1"})).grade == 3


# --- 一括設定のスクリプト ---

class _ScriptConn(_Conn):
	def __init__(self):
		super().__init__(None)
		self.updates = []
		self.commits = 0

	def cursor(self):
		return self

	def execute(self, sql, params=None):
		q = " ".join(sql.split())
		if q.startswith("UPDATE"):
			# 読み取りのあとに学年か学生番号が変わった行は更新しない
			assert q.endswith("WHERE id = %s AND grade IS NULL AND student_number = %s")
			self.updates.append(params)
		else:
			assert "WHERE grade IS NULL" in q

	def fetchall(self):
		return [("p1", "1A126001"), ("p2", "1A124001"), ("p3", "1A124002"), ("p4", "A1234567")]

	def commit(self):
		self.commits += 1


@pytest.mark.parametrize("apply", [False, True])
def test_script_writes_only_with_apply(monkeypatch, capsys, apply):
	conn = _ScriptConn()
	monkeypatch.setattr(set_student_grades, "_connect", lambda: conn)

	assert set_student_grades.main(["--apply"] if apply else []) == 0

	output = capsys.readouterr().out
	assert json.loads(output) == {
		"mode": "apply" if apply else "dry-run", "to_set": 3, "by_grade": {"1": 1, "3": 2}, "not_calculable": 1,
	}
	assert conn.updates == ([(1, "p1", "1A126001"), (3, "p2", "1A124001"), (3, "p3", "1A124002")] if apply else [])
	assert conn.commits == (1 if apply else 0)
	assert "1A12" not in output
