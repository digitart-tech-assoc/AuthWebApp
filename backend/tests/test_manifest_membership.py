"""管理画面の割当の保存で、会員種別（user_memberships）を更新することのテスト（#251）

- 会員種別のロールの割当が変わった人の、変わった種別の行だけを同じトランザクションで更新する
- admin の行は保存では変更しない
- 1 種別に複数ロールがある場合の一部だけの付け外し、member と sub垢 の両方などは拒否してロールバックする
"""

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import manifest as manifest_api
from app.core.auth import get_current_principal
from app.db import guild_repository, manifest_repository
from app.db.audit_repository import AuditContext, get_audit_context
from app.core.exceptions import MembershipAssignmentError
from tests.fake_role_db import FakeRoleDB

AUDIT = AuditContext(request_id="req-1", actor_sub="sub-1", actor_discord_id="111", operation="manifest_patch")
MEMBER, SUB, OBOG, PRE, ADMIN = "role-member", "role-sub", "role-obog", "role-pre", "role-admin"
USER = "100"


@pytest.fixture(autouse=True)
def role_env(monkeypatch):
	monkeypatch.setenv("MEMBER_ROLE_IDS", MEMBER)
	monkeypatch.setenv("SUB_USER_ROLE_IDS", SUB)
	monkeypatch.setenv("OBOG_ROLE_IDS", OBOG)
	monkeypatch.setenv("PRE_MEMBER_ROLE_ID", PRE)
	monkeypatch.setenv("ADMIN_ROLE_IDS", ADMIN)


@pytest.fixture
def db(monkeypatch):
	fake = FakeRoleDB()
	monkeypatch.setattr(manifest_repository, "_connect", fake.connect)
	monkeypatch.setattr(guild_repository, "_connect", fake.connect)
	return fake


def _patch(changes, audit=AUDIT):
	manifest_repository.patch_manifest_db([], [], [], [], changes, audit)


def _add(*user_ids):
	return {"added": list(user_ids), "removed": []}


def _remove(*user_ids):
	return {"added": [], "removed": list(user_ids)}


def _membership_logs(db):
	return [log for log in db.audit_logs if log["target_type"] == "membership"]


# --- 失効・付与 ---

@pytest.mark.parametrize(("role_id", "m_type"), [(MEMBER, "member"), (PRE, "pre_member"), (SUB, "sub_user"), (OBOG, "obog")])
def test_removing_role_removes_membership(db, role_id, m_type):
	db.assign(role_id, USER, "200")
	db.add_membership(USER, m_type)
	db.add_membership("200", m_type)

	_patch({role_id: _remove(USER)})

	assert db.membership_types_of(USER) == set()
	assert db.membership_types_of("200") == {m_type}
	assert _membership_logs(db) == [{
		"request_id": "req-1", "operation": "manifest_patch", "system": "db",
		"target_type": "membership", "target_id": USER, "action": "update",
		"before": None, "after": {"added": [], "removed": [m_type]},
		"actor_sub": "sub-1", "actor_discord_id": "111",
	}]


def test_adding_role_adds_membership_with_assigned_by(db):
	_patch({MEMBER: _add(USER)})

	assert db.memberships == {(USER, "member"): "111"}
	assert _membership_logs(db)[0]["after"] == {"added": ["member"], "removed": []}


def test_member_to_obog_does_not_leave_member(db):
	db.assign(MEMBER, USER)
	db.add_membership(USER, "member")

	_patch({MEMBER: _remove(USER), OBOG: _add(USER)})

	assert db.membership_types_of(USER) == {"obog"}
	assert _membership_logs(db)[0]["after"] == {"added": ["obog"], "removed": ["member"]}


def test_pre_member_to_member(db):
	db.assign(PRE, USER)
	db.add_membership(USER, "pre_member")

	_patch({PRE: _remove(USER), MEMBER: _add(USER)})

	assert db.membership_types_of(USER) == {"member"}


def test_unchanged_user_rows_are_kept(db):
	# 割当がなく行だけある人は、保存で割当を変えていないので失効させない
	db.assign(MEMBER, "200")
	db.add_membership(USER, "member")

	_patch({MEMBER: _add("200", "300")})

	assert db.membership_types_of(USER) == {"member"}
	assert db.membership_types_of("300") == {"member"}


def test_membership_added_by_other_operation_after_screen_opened_is_kept(db):
	# 管理者が画面を開いた後に、入会フローなどで USER に member の割当と行が付いた（#228）
	db.assign(MEMBER, "200")
	db.assign(MEMBER, USER)
	db.add_membership(USER, "member")

	# 管理者は画面上で 200 を外して保存する（USER は画面に表示されていない）
	_patch({MEMBER: _remove("200")})

	assert db.members_of(MEMBER) == {USER}
	assert db.membership_types_of(USER) == {"member"}
	assert _membership_logs(db) == []


def test_existing_row_is_not_overwritten(db):
	db.assign(MEMBER, USER)
	db.add_membership(USER, "member", assigned_by="original")
	db.add_membership("200", "member", assigned_by="original")

	_patch({MEMBER: _add("200")})

	assert db.memberships[("200", "member")] == "original"
	assert _membership_logs(db) == []


def test_admin_rows_are_not_changed_by_save(db):
	db.assign(ADMIN, USER)
	db.add_membership(USER, "admin")

	_patch({ADMIN: _remove(USER), MEMBER: _add("200")})

	assert db.membership_types_of(USER) == {"admin"}
	assert db.membership_types_of("200") == {"member"}


def test_non_membership_roles_do_not_touch_memberships(db):
	db.add_membership(USER, "member")

	_patch({"role-game": _add(USER, "200")})

	assert db.memberships == {(USER, "member"): None}
	assert not any("user_memberships" in sql for sql in db.executed)


def test_put_updates_memberships(db):
	db.assign(MEMBER, USER)
	db.add_membership(USER, "member")

	manifest_repository.replace_manifest([], [], {MEMBER: []}, AUDIT)

	assert db.membership_types_of(USER) == set()


def test_unconfigured_env_skips_membership_update(db, monkeypatch):
	monkeypatch.delenv("MEMBER_ROLE_IDS")
	db.assign(MEMBER, USER)
	db.add_membership(USER, "member")

	_patch({MEMBER: _remove(USER)})

	assert db.membership_types_of(USER) == {"member"}


# --- 1 種別に複数ロール ---

def test_partial_removal_of_multiple_member_roles_is_rejected(db, monkeypatch):
	monkeypatch.setenv("MEMBER_ROLE_IDS", f"{MEMBER},role-member-2")
	db.assign(MEMBER, USER)
	db.assign("role-member-2", USER)
	db.add_membership(USER, "member")

	with pytest.raises(MembershipAssignmentError):
		_patch({"role-member-2": _remove(USER)})

	assert db.members_of("role-member-2") == {USER}
	assert db.membership_types_of(USER) == {"member"}


def test_partial_addition_of_multiple_member_roles_is_rejected(db, monkeypatch):
	monkeypatch.setenv("MEMBER_ROLE_IDS", f"{MEMBER},role-member-2")

	with pytest.raises(MembershipAssignmentError):
		_patch({MEMBER: _add(USER)})

	assert db.members_of(MEMBER) == set()
	assert db.memberships == {}


def test_removing_all_multiple_member_roles_revokes(db, monkeypatch):
	monkeypatch.setenv("MEMBER_ROLE_IDS", f"{MEMBER},role-member-2")
	db.assign(MEMBER, USER)
	db.assign("role-member-2", USER)
	db.add_membership(USER, "member")

	_patch({MEMBER: _remove(USER), "role-member-2": _remove(USER)})

	assert db.membership_types_of(USER) == set()


# --- 同時に持てない種別 ---

@pytest.mark.parametrize(
	("held", "added"),
	[(MEMBER, SUB), (SUB, MEMBER), (MEMBER, PRE), (PRE, MEMBER), (PRE, SUB), (SUB, PRE)],
)
def test_exclusive_types_are_rejected(db, held, added):
	db.assign(held, USER)

	with pytest.raises(MembershipAssignmentError):
		_patch({added: _add(USER)})

	assert db.members_of(added) == set()
	assert db.audit_logs == []


@pytest.mark.parametrize(("row_type", "added"), [("sub_user", MEMBER), ("pre_member", MEMBER), ("member", SUB)])
def test_exclusive_type_held_only_by_row_is_rejected(db, row_type, added):
	# 行だけあり割当がない人にも、同時に持てない種別は付けられない
	db.add_membership(USER, row_type)

	with pytest.raises(MembershipAssignmentError):
		_patch({added: _add(USER)})

	assert db.members_of(added) == set()


def test_memberships_are_locked_with_common_lock(db):
	# 1 人ごとではなく、種別を変える全経路で共通のロック 1 つで直列化する（#264）
	_patch({MEMBER: _add("300", "200"), OBOG: _add("100"), "role-game": _add("400")})

	assert db.executed[0] == "SELECT pg_advisory_xact_lock(hashtext(%s))"
	assert set(db.advisory_locks) == {"membership"}


def test_other_type_cannot_be_added_to_partial_holder(db, monkeypatch):
	# 既存データで member ロールの一部だけを持つ人には、先に member を外さないと、ほかの種別を付けられない（#368）
	monkeypatch.setenv("MEMBER_ROLE_IDS", f"{MEMBER},role-member-2")
	db.assign(MEMBER, USER)

	with pytest.raises(MembershipAssignmentError):
		_patch({OBOG: _add(USER)})
	_patch({MEMBER: _remove(USER), OBOG: _add(USER)})

	assert db.membership_types_of(USER) == {"obog"}


def test_removing_sub_role_from_legacy_holder_only_removes_sub_user(db):
	# 既存データで member と sub垢 の両方を持つ人。sub垢 を外しても member には変更しない
	db.assign(MEMBER, USER)
	db.assign(SUB, USER)
	db.add_membership(USER, "sub_user")

	_patch({SUB: _remove(USER)})

	assert db.membership_types_of(USER) == set()
	assert db.members_of(MEMBER) == {USER}


def test_removing_member_role_from_legacy_holder_is_allowed(db):
	db.assign(MEMBER, USER)
	db.assign(SUB, USER)
	db.add_membership(USER, "sub_user")

	_patch({MEMBER: _remove(USER)})

	assert db.membership_types_of(USER) == {"sub_user"}


def test_third_type_cannot_be_added_to_legacy_holder(db):
	db.assign(MEMBER, USER)
	db.assign(SUB, USER)

	with pytest.raises(MembershipAssignmentError):
		_patch({OBOG: _add(USER)})

	assert db.membership_types_of(USER) == set()


# --- エンドポイント ---

@pytest.fixture
def client():
	main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "sub-1", "discord_id": "111", "app_role": "admin"}
	main.app.dependency_overrides[get_audit_context] = lambda: AuditContext("fixed-req", "sub-1", "111")
	yield TestClient(main.app)
	main.app.dependency_overrides.clear()


def _raise(*_args, **_kwargs):
	raise MembershipAssignmentError(MembershipAssignmentError.EXCLUSIVE, USER, ("member", "sub_user"))


def test_patch_endpoint_returns_400_on_invalid_membership(client, monkeypatch):
	monkeypatch.setattr(manifest_api, "fetch_protected_role_ids", AsyncMock(return_value=frozenset()))
	monkeypatch.setattr(manifest_api, "patch_manifest_db", _raise)

	res = client.patch("/api/v1/manifest", json={"role_assignment_changes": {SUB: _add(USER)}})

	assert res.status_code == 400
	assert res.json()["detail"] == {
		"code": "membership_assignment_invalid",
		"message": "100: 会員種別 'member' と 'sub_user' のロールを同時に付けることはできません",
		"discord_id": USER,
		"membership_types": ["member", "sub_user"],
		"reason": "exclusive",
	}


def test_patch_endpoint_returns_cause_of_partial_membership(client, monkeypatch):
	"""種別のロールの一部だけを付け外しした場合も、原因の Discord ID・種別・理由を返す（#263）。"""
	def _raise_partial(*_args, **_kwargs):
		raise MembershipAssignmentError(MembershipAssignmentError.PARTIAL, USER, ("member",))

	monkeypatch.setattr(manifest_api, "fetch_protected_role_ids", AsyncMock(return_value=frozenset()))
	monkeypatch.setattr(manifest_api, "patch_manifest_db", _raise_partial)

	res = client.patch("/api/v1/manifest", json={"role_assignment_changes": {SUB: _add(USER)}})

	assert res.status_code == 400
	detail = res.json()["detail"]
	assert detail["code"] == "membership_assignment_invalid"
	assert (detail["discord_id"], detail["membership_types"], detail["reason"]) == (USER, ["member"], "partial")


def test_put_endpoint_returns_400_on_invalid_membership(client, monkeypatch):
	monkeypatch.setattr(manifest_api, "fetch_protected_role_ids", AsyncMock(return_value=frozenset()))
	monkeypatch.setattr(manifest_api, "replace_manifest", _raise)

	res = client.put("/api/v1/manifest", json={"role_assignments": {SUB: [USER]}})

	assert res.status_code == 400


# --- 学年のロール（#352） ---

@pytest.mark.parametrize(("changes", "held"), [
	pytest.param({MEMBER: _remove(USER), OBOG: _add(USER)}, set(), id="obog"),
	pytest.param({MEMBER: _remove(USER)}, {"grade-b4"}, id="neither"),
])
def test_grade_roles_are_removed_when_saved_as_obog(db, changes, held):
	db.add_category("c1", "学年")
	db.add_role("grade-b4", "B4", category_id="c1")
	db.assign(MEMBER, USER)
	db.assign("grade-b4", USER)
	db.add_membership(USER, "member")

	_patch(changes)

	assert {role_id for role_id, user_id in db.assignments if user_id == USER} - {MEMBER, OBOG} == held


def test_unmanageable_grade_role_is_kept_when_saved_as_obog(db):
	# Bot が操作できないロールは push で Discord から外れないため、割当も残す（#418）
	db.add_category("c1", "学年")
	db.add_role("grade-b3", "B3", category_id="c1")
	db.add_role("grade-b4", "B4", category_id="c1")
	for role_id in (MEMBER, "grade-b3", "grade-b4"):
		db.assign(role_id, USER)
	db.add_membership(USER, "member")

	manifest_repository.patch_manifest_db(
		[], [], [], [], {MEMBER: _remove(USER), OBOG: _add(USER)}, AUDIT, protected_role_ids=frozenset({"grade-b4"}),
	)

	assert (db.members_of("grade-b3"), db.members_of("grade-b4")) == (set(), {USER})


# --- サブアカウントの追従（#343） ---

@pytest.fixture
def sub_accounts(db):
	"""USER（member）に 2 つのサブアカウントがあり、対応のないサブアカウント（300）もいる状態"""
	db.assign(MEMBER, USER, "200")
	db.add_membership(USER, "member")
	db.add_membership("200", "member")
	for sub_id, owner in (("901", USER), ("902", USER), ("903", "200"), ("300", None)):
		db.assign(SUB, sub_id)
		db.add_membership(sub_id, "sub_user", owner=owner)
	return db


def _sub_users(db):
	return {d for d, t in db.memberships if t == "sub_user"}


def test_losing_membership_removes_own_sub_accounts(sub_accounts):
	db = sub_accounts

	_patch({MEMBER: _remove(USER)})

	assert _sub_users(db) == {"903", "300"}
	assert db.members_of(SUB) == {"903", "300"}
	assert db.owners == {"903": "200"}
	logs = [(log["target_type"], log["target_id"], log["before"], log["after"]) for log in db.audit_logs if log["target_id"] == "901"]
	assert logs == [
		("membership", "901", {"owner_discord_id": USER}, {"added": [], "removed": ["sub_user"]}),
		("member_roles", "901", None, {"added": [], "removed": [SUB]}),
	]
	assert {log["request_id"] for log in db.audit_logs} == {"req-1"}


def test_member_to_obog_keeps_sub_accounts(sub_accounts):
	_patch({MEMBER: _remove(USER), OBOG: _add(USER)})

	assert _sub_users(sub_accounts) == {"901", "902", "903", "300"}


def test_losing_one_of_member_and_obog_keeps_sub_accounts(sub_accounts):
	sub_accounts.assign(OBOG, USER)
	sub_accounts.add_membership(USER, "obog")

	_patch({OBOG: _remove(USER)})
	assert "901" in _sub_users(sub_accounts)

	_patch({MEMBER: _remove(USER)})
	assert "901" not in _sub_users(sub_accounts)


@pytest.mark.parametrize("env_var", ["MEMBER_ROLE_IDS", "OBOG_ROLE_IDS", "SUB_USER_ROLE_IDS"])
def test_sub_accounts_are_kept_when_role_ids_are_not_configured(sub_accounts, monkeypatch, caplog, env_var):
	# 未設定の種別は一般ロールとして扱うため、退会かどうかの判定や sub垢 の割当の削除ができない
	db = sub_accounts
	lost = MEMBER
	if env_var == "MEMBER_ROLE_IDS":
		lost = OBOG
		db.memberships.pop((USER, "member"))
		db.assign(OBOG, USER)
		db.add_membership(USER, "obog")
	monkeypatch.setenv(env_var, "")

	_patch({lost: _remove(USER), **({OBOG: _add(USER)} if env_var == "OBOG_ROLE_IDS" else {})})

	assert _sub_users(db) == {"901", "902", "903", "300"}
	assert db.members_of(SUB) == {"901", "902", "903", "300"}
	assert db.owners == {"901": USER, "902": USER, "903": "200"}
	assert [log["target_id"] for log in _membership_logs(db)] == [USER]
	warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
	assert len(warnings) == 1
	assert env_var in warnings[0] and USER in warnings[0]


def test_no_warning_without_sub_accounts(db, monkeypatch, caplog):
	db.assign(MEMBER, USER)
	db.add_membership(USER, "member")
	monkeypatch.setenv("OBOG_ROLE_IDS", "")

	_patch({MEMBER: _remove(USER)})

	assert [r for r in caplog.records if r.levelname == "WARNING"] == []


def test_assignment_without_row_keeps_sub_accounts_until_it_is_removed(sub_accounts):
	# OB/OG ロールの割当だけがあり、obog の行がない人
	db = sub_accounts
	db.assign(OBOG, USER)

	_patch({MEMBER: _remove(USER)})
	assert _sub_users(db) == {"901", "902", "903", "300"}
	assert db.members_of(SUB) == {"901", "902", "903", "300"}

	# 割当もなくなれば外す（obog の行の削除は起きない）
	_patch({OBOG: _remove(USER)})
	assert _sub_users(db) == {"903", "300"}
	assert db.members_of(SUB) == {"903", "300"}


def test_removing_sub_role_records_owner(sub_accounts):
	_patch({SUB: _remove("901", "300")})

	assert {log["target_id"]: log["before"] for log in _membership_logs(sub_accounts)} == {
		"901": {"owner_discord_id": USER}, "300": None,
	}
	assert "901" not in sub_accounts.owners


def test_sub_account_changed_in_same_save_is_handled_once(sub_accounts):
	# 本アカウントの失効と同じ保存で、サブアカウントの 1 つを member に変える
	_patch({MEMBER: {"added": ["901"], "removed": [USER]}, SUB: _remove("901")})

	assert sub_accounts.membership_types_of("901") == {"member"}
	assert sub_accounts.membership_types_of("902") == set()


def test_failed_save_keeps_sub_accounts(sub_accounts):
	sub_accounts.fail_audit_insert = True

	with pytest.raises(Exception):
		_patch({MEMBER: _remove(USER)})

	assert _sub_users(sub_accounts) == {"901", "902", "903", "300"}
	assert sub_accounts.owners["901"] == USER


# --- サブアカウントの持ち主（#364） ---

OWNER = "500"


def _patch_sub(changes, owners):
	manifest_repository.patch_manifest_db([], [], [], [], changes, AUDIT, sub_account_owners=owners)


@pytest.mark.parametrize("owner_type", ["member", "obog"])
def test_sub_account_is_saved_with_owner(db, owner_type):
	db.add_membership(OWNER, owner_type)
	db.assign(PRE, USER)
	db.add_membership(USER, "pre_member")

	_patch_sub({SUB: _add(USER), PRE: _remove(USER)}, {USER: OWNER})

	assert db.membership_types_of(USER) == {"sub_user"}
	assert db.memberships[(USER, "sub_user")] == "111"
	assert db.owners == {USER: OWNER}
	assert [log["after"] for log in _membership_logs(db)] == [
		{"added": ["sub_user"], "removed": ["pre_member"], "owner_discord_id": OWNER},
	]


def test_put_saves_sub_account_with_owner(db):
	db.add_membership(OWNER, "member")

	manifest_repository.replace_manifest([], [], {SUB: [USER]}, AUDIT, sub_account_owners={USER: OWNER})

	assert db.owners == {USER: OWNER}


def _owner_has_sub_account(db):
	db.add_membership(OWNER, "member")
	db.add_membership("901", "sub_user", owner=OWNER)


def _with_owner(db):
	db.add_membership(OWNER, "member")


def _paid(db):
	_with_owner(db)
	db.paid_ids.add(USER)


def _has_profile(db):
	_with_owner(db)
	db.student_profiles[USER] = "profile-1"


@pytest.mark.parametrize(("arrange", "owners", "reason"), [
	pytest.param(_with_owner, {}, "owner_required", id="missing"),
	pytest.param(_with_owner, {USER: ""}, "owner_required", id="empty"),
	pytest.param(_with_owner, {USER: USER}, "owner_not_eligible", id="self"),
	pytest.param(lambda db: None, {USER: OWNER}, "owner_not_eligible", id="no membership"),
	pytest.param(lambda db: db.add_membership(OWNER, "pre_member"), {USER: OWNER}, "owner_not_eligible", id="pre_member"),
	pytest.param(lambda db: db.add_membership(OWNER, "sub_user"), {USER: OWNER}, "owner_not_eligible", id="sub_user"),
	pytest.param(_owner_has_sub_account, {USER: OWNER}, "owner_limit_reached", id="limit"),
	pytest.param(_paid, {USER: OWNER}, "has_member_records", id="paid"),
	pytest.param(_has_profile, {USER: OWNER}, "has_member_records", id="profile"),
])
def test_invalid_sub_account_owner_is_rejected(db, arrange, owners, reason):
	arrange(db)
	before = (dict(db.memberships), dict(db.owners))

	with pytest.raises(MembershipAssignmentError) as exc_info:
		_patch_sub({SUB: _add(USER)}, owners)

	assert (exc_info.value.reason, exc_info.value.discord_id) == (reason, USER)
	assert (dict(db.memberships), dict(db.owners)) == before
	assert db.members_of(SUB) == set()
	assert db.audit_logs == []


def test_one_owner_cannot_get_two_sub_accounts_in_same_save(db):
	db.add_membership(OWNER, "member")

	with pytest.raises(MembershipAssignmentError) as exc_info:
		_patch_sub({SUB: _add(USER, "200")}, {USER: OWNER, "200": OWNER})

	assert exc_info.value.reason == "owner_limit_reached"
	assert db.owners == {}


def test_owner_is_checked_with_state_after_save(db):
	# 持ち主（500）の種別は、サブアカウント（100）より後に更新される
	_patch_sub({SUB: _add(USER), MEMBER: _add(OWNER)}, {USER: OWNER})
	assert db.owners == {USER: OWNER}

	# 会員でなくなる人は、同じ保存で持ち主にできない
	db.assign(MEMBER, "600")
	db.add_membership("600", "member")
	with pytest.raises(MembershipAssignmentError):
		_patch_sub({SUB: _add("200"), MEMBER: _remove("600")}, {"200": "600"})


def test_sub_account_can_be_replaced_in_same_save(db):
	_owner_has_sub_account(db)
	db.assign(SUB, "901")

	_patch_sub({SUB: {"added": [USER], "removed": ["901"]}}, {USER: OWNER})

	assert db.owners == {USER: OWNER}


def test_existing_sub_account_does_not_need_owner(db):
	# 行だけあり割当がない人に sub垢 の割当を付ける保存は、持ち主も支払いの記録も確認しない
	db.add_membership(USER, "sub_user")
	db.paid_ids.add(USER)

	_patch_sub({SUB: _add(USER)}, {})

	assert db.members_of(SUB) == {USER}
	assert db.owners == {}


@pytest.mark.parametrize(("method", "func", "body"), [
	("patch", "patch_manifest_db", {"role_assignment_changes": {SUB: _add(USER)}}),
	("put", "replace_manifest", {"role_assignments": {SUB: [USER]}}),
])
def test_endpoints_pass_owners_and_return_reason(client, monkeypatch, method, func, body):
	received = {}

	def _reject(*_args, **kwargs):
		received.update(kwargs)
		raise MembershipAssignmentError(MembershipAssignmentError.OWNER_LIMIT_REACHED, USER, ("sub_user",))

	monkeypatch.setattr(manifest_api, "fetch_protected_role_ids", AsyncMock(return_value=frozenset()))
	monkeypatch.setattr(manifest_api, func, _reject)

	res = getattr(client, method)("/api/v1/manifest", json={**body, "sub_account_owners": {USER: OWNER}})

	assert received["sub_account_owners"] == {USER: OWNER}
	assert res.status_code == 400
	assert res.json()["detail"] == {
		"code": "membership_assignment_invalid",
		"message": "100: 持ち主のサブアカウントの数が上限に達しています",
		"discord_id": USER, "membership_types": ["sub_user"], "reason": "owner_limit_reached",
	}
