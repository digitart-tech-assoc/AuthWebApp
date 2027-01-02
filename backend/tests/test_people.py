"""人（people）と Discord アカウント（discord_accounts）への移行と書き込みを、実際の PostgreSQL で確かめるテスト（#364）

MIGRATION_TEST_DATABASE_URL があるときだけ実行する（test_schema_from_alembic.py と同じ）。
"""

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import psycopg
import pytest

from app.core.exceptions import PaymentRecordError
from app.db import connection
from app.db.audit_repository import AuditContext
from app.db.guild_repository import save_guild_members
from app.db.manifest_repository import patch_manifest_db
from app.db.membership_repository import (
	add_to_member_list,
	cleanup_expired_pre_members,
	get_pre_member_list_with_users,
	reconcile_admin_memberships,
	register_pre_member,
	set_admin_membership,
)
from app.db.otp_repository import link_discord_account
from app.db.payment_repository import cancel_paid_invitation, get_paid_invitation_history, register_paid_invitation
from app.db.sub_account_repository import create_invite, register_sub_account
from app.db.user_repository import _upsert_user_record, is_paid_invitation
from app.scripts import sync_people as script
from app.services import discord_client
from tests.test_schema_from_alembic import _alembic, _query, _temporary_db

pytestmark = pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="MIGRATION_TEST_DATABASE_URL が未設定")

AUDIT = AuditContext("req-1", "sub-1", "999", "manifest_patch")
MEMBER, SUB, OBOG, PRE = "r-member", "r-sub", "r-obog", "r-pre"

ACCOUNTS = """
SELECT a.discord_id, a.account_type,
	(SELECT string_agg(b.discord_id, '+' ORDER BY b.discord_id) FROM discord_accounts b WHERE b.person_id = a.person_id),
	CASE WHEN a.joined_at IS NULL THEN 'none' WHEN a.left_at IS NULL THEN 'in' ELSE 'left' END
FROM discord_accounts a ORDER BY a.discord_id
"""

# 1: member・admin / 2: 1 のサブアカウント（支払いあり）/ 3: 仮会員 / 4: Bot など、記録がない / 5: サーバーにいない会員
# 6: 持ち主の分からないサブアカウント / 7: ログインしただけ / 8: 申請だけ
OLD_ROWS = """
INSERT INTO role_manifests (role_id, name, position) VALUES ('r-member', 'member', 1);
INSERT INTO guild_members (user_id, username) SELECT i, 'user-' || i FROM unnest(ARRAY['1', '2', '3', '4', '6']) AS i;
INSERT INTO user_memberships (discord_id, membership_type, owner_discord_id) VALUES
	('1', 'member', NULL), ('1', 'admin', NULL), ('2', 'sub_user', '1'), ('3', 'pre_member', NULL), ('6', 'sub_user', NULL);
INSERT INTO user_memberships (discord_id, membership_type, created_at) VALUES ('5', 'member', '2026-05-01T00:00:00Z');
INSERT INTO paid_invitations (discord_id) VALUES ('2');
INSERT INTO users (user_id, discord_id) VALUES ('a', '7'), ('b', NULL);
INSERT INTO join_requests (id, email, name, form_type, discord_id) VALUES ('j', 'x@example.com', '見本', 'aoyama-student', '8');
INSERT INTO role_member_assignments VALUES ('r-member', '1'), ('gone', '1');
"""


def _switch_with_cli(url, discord_id, role, *, sync=True):
	"""コマンド版の切り替え（dev_switch_role.py）を実行し、案内のとおり sync_people で people などを合わせる"""
	cli = Path(__file__).resolve().parents[2] / "dev_switch_role.py"
	result = subprocess.run(
		[sys.executable, str(cli), role, "--discord-id", discord_id], capture_output=True, text=True,
		env={**os.environ, "DATABASE_URL": url, "PYTHONIOENCODING": "utf-8"},
	)
	assert result.returncode == 0, result.stderr
	if sync:
		script.run(apply=True)


@pytest.fixture(scope="module")
def head_url():
	with _temporary_db() as url:
		_alembic(url, "upgrade", "head")
		yield url


@pytest.fixture
def db(head_url, monkeypatch):
	"""空の DB。Backend の関数の接続先にし、終わったら全行を消す"""
	monkeypatch.setenv("MEMBER_ROLE_IDS", MEMBER)
	monkeypatch.setenv("SUB_USER_ROLE_IDS", SUB)
	monkeypatch.setenv("OBOG_ROLE_IDS", OBOG)
	monkeypatch.setenv("PRE_MEMBER_ROLE_ID", PRE)
	connection.dispose_pool()
	monkeypatch.setattr(connection, "DATABASE_URL", head_url)
	yield head_url
	# どのテストでも、書き込みの後に食い違いが残っていないこと
	remaining = script.run(apply=False)
	connection.dispose_pool()
	tables = ", ".join(row[0] for row in _query(
		head_url, "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'",
	))
	_query(head_url, f"TRUNCATE {tables} CASCADE")
	assert set(remaining.values()) <= {0}


def _accounts(url):
	return {row[0]: row[1:] for row in _query(url, ACCOUNTS)}


def _people(url):
	"""(人の数, 退会・失効した人の数)"""
	return _query(url, "SELECT count(*), count(withdrawn_at) FROM people")[0]


def _save(changes, owners=None):
	patch_manifest_db([], [], [], [], changes, AUDIT, sub_account_owners=owners)


def _add(*ids):
	return {"added": list(ids), "removed": []}


def _remove(*ids):
	return {"added": [], "removed": list(ids)}


# --- 移行 ---

def test_migration_moves_existing_data():
	with _temporary_db() as url:
		_alembic(url, "upgrade", "0019_year_end_applied_at")
		_query(url, OLD_ROWS)
		_alembic(url, "upgrade", "0020_people")

		expected = {
			"1": ("main", "1+2", "in"),
			"2": ("sub", "1+2", "in"),
			"3": ("main", "3", "in"),
			"4": ("main", None, "in"),
			"5": ("main", "5", "left"),
			"6": ("main", None, "in"),
			"7": ("main", None, "none"),
			"8": ("main", "8", "none"),
		}
		assert _accounts(url) == expected
		assert _people(url) == (4, 0)
		assert _query(url, "SELECT discord_id FROM discord_accounts WHERE is_admin") == [("1",)]
		assert _query(url, "SELECT joined_at = '2026-05-01T00:00:00Z' FROM discord_accounts WHERE discord_id = '5'") == [(True,)]
		assert _query(url, "SELECT role_id FROM role_member_assignments") == [("r-member",)]

		# 取り消してもう一度適用しても、同じ結果になる
		_alembic(url, "downgrade", "0019_year_end_applied_at")
		_alembic(url, "upgrade", "0020_people")
		assert _accounts(url) == expected


def test_script_applies_changes_made_by_old_code(db):
	_query(db, OLD_ROWS)

	preview = script.run(apply=False)
	assert (preview["accounts_added"], preview["people_added"], preview["subs_linked"], preview["payments_added"]) == (8, 4, 1, 1)
	assert _accounts(db) == {}

	assert script.run(apply=True) == preview
	assert _accounts(db)["2"] == ("sub", "1+2", "in")
	assert _people(db) == (4, 0)


@pytest.mark.parametrize("sql", [
	pytest.param("INSERT INTO discord_accounts (discord_id, account_type) VALUES ('1', 'sub')", id="sub without person"),
	pytest.param("INSERT INTO discord_accounts (discord_id, left_at) VALUES ('1', now())", id="left without joined"),
	pytest.param(
		"WITH p AS (INSERT INTO people DEFAULT VALUES RETURNING id) "
		"INSERT INTO discord_accounts (discord_id, person_id, joined_at) SELECT d, id, now() FROM p, unnest(ARRAY['1', '2']) d",
		id="two active main accounts",
	),
])
def test_invalid_rows_are_rejected(db, sql):
	with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.UniqueViolation)):
		_query(db, sql)


# --- 書き込み ---

def test_join_creates_person_and_login_does_not(db):
	_upsert_user_record("user-7", "7")
	register_pre_member("3", "P")

	assert _accounts(db) == {"3": ("main", "3", "in"), "7": ("main", None, "none")}

	# ログインした後に参加すると、人ができる
	register_pre_member("7", "P")
	assert _accounts(db)["7"] == ("main", "7", "in")


def test_request_link_and_later_join_use_same_person(db):
	_query(db, """
		INSERT INTO join_requests (id, email, name, form_type, link_token_hash, link_token_expires_at)
		VALUES ('j', 'x@example.com', '見本', 'aoyama-student', 'hash', now() + interval '1 hour')
	""")

	assert link_discord_account("hash", "8")
	assert _accounts(db) == {"8": ("main", "8", "none")}

	register_pre_member("8", "P")
	assert _accounts(db) == {"8": ("main", "8", "in")}
	assert _people(db) == (1, 0)


def test_concurrent_writes_create_only_one_person(db):
	barrier = threading.Barrier(4, timeout=10)
	errors = []

	def _run(func, *args):
		barrier.wait()
		try:
			func(*args)
		except Exception as exc:  # noqa: BLE001 スレッドの失敗を、下の assert で示す
			errors.append(exc)

	threads = [threading.Thread(target=_run, args=args) for args in (
		(register_paid_invitation, "5"), (register_pre_member, "5", "P"), (_upsert_user_record, "user-5", "5"),
		(save_guild_members, [{"user_id": "5", "username": "sample"}]),
	)]
	for thread in threads:
		thread.start()
	for thread in threads:
		thread.join(timeout=20)

	assert errors == []
	assert _accounts(db) == {"5": ("main", "5", "in")}
	assert _people(db) == (1, 0)


def test_guild_sync_locks_left_accounts_in_id_order(db):
	"""退出した人（1）の行を先にロックした処理が、参加中の持ち主（2）の行を待っても、デッドロックしない"""
	stay = {"user_id": "2", "username": "sample"}
	save_guild_members([{"user_id": "1", "username": "sample"}, stay])
	errors = []

	def _sync():
		try:
			save_guild_members([stay])
		except Exception as exc:  # noqa: BLE001 スレッドの失敗を、下の assert で示す
			errors.append(exc)

	lock = "SELECT 1 FROM discord_accounts WHERE discord_id = %s FOR UPDATE"
	waiting = "SELECT 1 FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"
	thread = threading.Thread(target=_sync)
	with psycopg.connect(db) as conn:
		conn.execute(lock, ("1",))
		thread.start()
		deadline = time.monotonic() + 10
		while not _query(db, waiting):
			assert time.monotonic() < deadline, "同期が、退出した人の行を待っていない"
			time.sleep(0.05)
		# 同期が 2 の行を先にロックしていれば、ここで待たずに失敗する
		conn.execute(lock + " NOWAIT", ("2",))
	thread.join(timeout=20)

	assert errors == []
	assert {i: row[2] for i, row in _accounts(db).items()} == {"1": "left", "2": "in"}


def test_payment_creates_person(db):
	register_paid_invitation("5")
	assert _accounts(db) == {"5": ("main", "5", "none")}


def test_leave_and_rejoin(db):
	_save({MEMBER: _add("1")})
	save_guild_members([
		{"user_id": "1", "username": "old", "joined_at": "2026-04-01T00:00:00+00:00"},
		{"user_id": "4", "username": "bot", "joined_at": None},
	])
	assert _query(db, "SELECT username, joined_at = '2026-04-01T00:00:00Z' FROM discord_accounts WHERE discord_id = '1'") == [("old", True)]

	save_guild_members([{"user_id": "4", "username": "bot"}])
	# サーバーを抜けただけでは、退会にしない
	assert _accounts(db) == {"1": ("main", "1", "left"), "4": ("main", None, "in")}
	assert _people(db) == (1, 0)

	# 会員が戻ってきたら、次の同期を待たずに参加中にする
	register_pre_member("1", "P")
	assert _accounts(db)["1"] == ("main", "1", "in")
	assert _query(db, "SELECT joined_at > '2026-04-02' FROM discord_accounts WHERE discord_id = '1'") == [(True,)]

	save_guild_members([
		{"user_id": "1", "username": "new", "joined_at": "2026-10-01T00:00:00+00:00"}, {"user_id": "4", "username": "bot"},
	])
	assert _query(db, "SELECT username, joined_at = '2026-10-01T00:00:00Z' FROM discord_accounts WHERE discord_id = '1'") == [("new", True)]


def test_sub_account_moves_to_owner_and_back(db):
	register_pre_member("2", "P")
	_save({MEMBER: _add("1")})
	assert _people(db) == (2, 0)

	# 参加したときに作られた人は、持ち主の人に付け替えると消える
	_save({PRE: _remove("2"), SUB: _add("2")}, {"2": "1"})
	assert _accounts(db)["2"] == ("sub", "1+2", "in")
	assert _people(db) == (1, 0)

	_save({SUB: _remove("2")})
	assert _accounts(db)["2"] == ("main", None, "in")
	assert _people(db) == (1, 0)


@pytest.mark.parametrize("changes, withdrawn", [
	pytest.param({SUB: _remove("2")}, 0, id="owner stays"),
	pytest.param({MEMBER: _remove("1")}, 2, id="owner withdraws"),
	pytest.param({SUB: _remove("2"), MEMBER: _remove("1")}, 2, id="both removed"),
])
def test_released_sub_account_is_withdrawn_only_with_owner(db, changes, withdrawn):
	"""申請の記録があるサブアカウントには、外したときに人を作る。本アカウントが会員のままなら、退会にしない"""
	_query(db, "INSERT INTO join_requests (id, email, name, form_type, discord_id) VALUES ('j', 'x@example.com', '見本', 'aoyama-student', '2')")
	_save({MEMBER: _add("1"), SUB: _add("2")}, {"2": "1"})
	assert _people(db) == (1, 0)

	_save(changes)

	assert _accounts(db) == {"1": ("main", "1", "none"), "2": ("main", "2", "none")}
	assert _people(db) == (2, withdrawn)


def test_owner_becoming_member_in_same_save(db):
	_save({SUB: _add("1"), MEMBER: _add("2")}, {"1": "2"})
	assert _accounts(db) == {"1": ("sub", "1+2", "none"), "2": ("main", "1+2", "none")}


def test_sub_account_registered_by_invite(db):
	_save({MEMBER: _add("1")})
	register_pre_member("2", "P")
	create_invite("1", "hash")

	register_sub_account("hash", "2", AUDIT)

	assert _accounts(db)["2"] == ("sub", "1+2", "in")
	assert _people(db) == (1, 0)


def test_withdrawal_releases_sub_accounts_and_can_be_undone(db):
	_save({MEMBER: _add("1"), SUB: _add("2")}, {"2": "1"})

	_save({MEMBER: _remove("1")})
	assert _accounts(db) == {"1": ("main", "1", "none"), "2": ("main", None, "none")}
	assert _people(db) == (1, 1)

	_save({OBOG: _add("1")})
	assert _accounts(db)["1"] == ("main", "1", "none")
	assert _people(db) == (1, 0)


def test_member_to_obog_is_not_withdrawal(db):
	_save({MEMBER: _add("1"), SUB: _add("2")}, {"2": "1"})
	_save({MEMBER: _remove("1"), OBOG: _add("1")})
	assert _accounts(db)["2"] == ("sub", "1+2", "none")
	assert _people(db) == (1, 0)


def test_expired_pre_member_is_withdrawn(db):
	register_pre_member("3", "P")
	_query(db, "UPDATE memberships SET started_at = '2020-04-01', expires_at = '2021-04-30'")

	assert cleanup_expired_pre_members() == {"removed": 1}
	assert _accounts(db) == {"3": ("main", "3", "in")}
	assert _people(db) == (1, 1)

	register_pre_member("3", "P")
	assert _people(db) == (1, 0)


def test_admin_flag_follows_membership(db):
	set_admin_membership("1", True)
	reconcile_admin_memberships({"1", "2"}, {"1", "2"})
	assert _query(db, "SELECT discord_id FROM discord_accounts WHERE is_admin ORDER BY 1") == [("1",), ("2",)]
	# admin だけの人には、人を作らない
	assert _people(db) == (0, 0)

	set_admin_membership("1", False)
	assert _query(db, "SELECT discord_id FROM discord_accounts WHERE is_admin") == [("2",)]


def test_former_account_is_kept_on_return(db):
	register_pre_member("1", "P")
	# 統合（#429）の後と同じく、会員種別は残っていない
	_query(db, "UPDATE discord_accounts SET account_type = 'former', left_at = now(); DELETE FROM user_memberships")
	script.run(apply=True)

	assert register_pre_member("1", "P")["membership_type"] == "former"

	assert _accounts(db) == {"1": ("former", "1", "in")}
	assert _query(db, "SELECT count(*) FROM user_memberships") == [(0,)]


def test_dev_role_switcher_does_not_break_accounts(db):
	for role in ("member", "sub_user", "none", "pre_member"):
		_switch_with_cli(db, "1", role)
		assert _accounts(db) == {"1": ("main", "1", "none")}
	assert _people(db) == (1, 0)


@pytest.mark.asyncio
async def test_joined_at_is_read_from_discord(db):
	member = {"user": {"id": "1", "username": "sample"}, "roles": [], "joined_at": "2026-04-01T00:00:00.000000+00:00"}
	transport = httpx.MockTransport(lambda request: httpx.Response(200, json=[member], request=request))
	async with httpx.AsyncClient(transport=transport) as client:
		save_guild_members(await discord_client.fetch_all_guild_members("guild", "token", client=client))

	assert _query(db, "SELECT joined_at = '2026-04-01T00:00:00Z' FROM discord_accounts") == [(True,)]


# --- 支払い（#365） ---

PAYMENTS = """
SELECT (SELECT string_agg(a.discord_id, '+' ORDER BY a.discord_id) FROM discord_accounts a WHERE a.person_id = p.person_id),
	p.note, p.recorded_by, p.voided_by, p.void_reason
FROM payments p ORDER BY p.recorded_at, p.voided_at NULLS LAST, p.note
"""
RECORDER = {"999"}
# 1: 有効な支払い / 2: 1 のサブアカウント名義の支払い / 3: 取り消してから、もう一度記録した / 9: 取り消しただけで、ほかに記録がない
OLD_PAYMENTS = """
INSERT INTO user_memberships (discord_id, membership_type, owner_discord_id) VALUES
	('1', 'member', NULL), ('2', 'sub_user', '1'), ('3', 'pre_member', NULL);
INSERT INTO paid_invitations (id, discord_id, note, assigned_by, assigned_at) VALUES
	('a', '1', 'first', '999', '2026-03-31T00:00:00Z'), ('b', '2', 'by sub', '999', '2026-04-02T00:00:00Z'),
	('not-uuid', '3', 'again', '999', '2026-04-05T00:00:00Z');
INSERT INTO role_audit_logs
	(id, occurred_at, request_id, operation, system, target_type, target_id, action, before, after, actor_sub, actor_discord_id)
VALUES
	('x', '2026-04-04T00:00:00Z', 'r', 'payment_cancel', 'db', 'paid_invitation', '3', 'delete',
	 '{"note": "wrong", "assigned_by": "999", "assigned_at": "2026-04-03T00:00:00.123456+00:00"}', '{"reason": "mistake"}', 's', '999'),
	('y', '2026-04-07T00:00:00Z', 'r', 'payment_cancel', 'db', 'paid_invitation', '9', 'delete',
	 '{"note": null, "assigned_by": "sub-1", "assigned_at": "2026-04-06T00:00:00+00:00"}', '{"reason": "gone"}', 'sub-1', NULL);
"""
DUPLICATED = "同じ人の支払いが重複していたため（#365 の移行）"
IMPORTED = [
	("1+2", "first", "999", None, None),
	("1+2", "by sub", "999", None, DUPLICATED),
	("3", "wrong", "999", "999", "mistake"),
	("3", "again", "999", None, None),
	("9", None, "sub-1", "sub-1", "gone"),
]


def _old_code_records(url, discord_id, note):
	_query(url, f"INSERT INTO paid_invitations (discord_id, note, assigned_by) VALUES ('{discord_id}', '{note}', '999')")


def _old_code_cancels(url, discord_id):
	_query(url, f"""
		INSERT INTO role_audit_logs
			(request_id, operation, system, target_type, target_id, action, before, after, actor_discord_id)
		SELECT 'r', 'payment_cancel', 'db', 'paid_invitation', discord_id, 'delete',
			jsonb_build_object('note', note, 'assigned_by', assigned_by, 'assigned_at', assigned_at), '{{"reason": "old"}}', '999'
		FROM paid_invitations WHERE discord_id = '{discord_id}'
	""")
	_query(url, f"DELETE FROM paid_invitations WHERE discord_id = '{discord_id}'")


def test_migration_moves_payments():
	with _temporary_db() as url:
		_alembic(url, "upgrade", "0019_year_end_applied_at")
		_query(url, OLD_PAYMENTS)
		_alembic(url, "upgrade", "head")
		assert _query(url, PAYMENTS) == IMPORTED
		assert _query(url, "SELECT recorded_at = '2026-04-03T00:00:00.123456Z' FROM payments WHERE note = 'wrong'") == [(True,)]

		_alembic(url, "downgrade", "0020_people")
		_alembic(url, "upgrade", "head")
		assert _query(url, PAYMENTS) == IMPORTED
		assert _query(url, "SELECT count(*) FROM paid_invitations") == [(3,)]


def test_script_imports_payments_like_migration(db):
	_query(db, OLD_PAYMENTS)
	result = script.run(apply=True)
	assert (result["payments_added"], result["payments_voided"]) == (5, 0)
	assert _query(db, PAYMENTS) == IMPORTED


def test_script_imports_changes_made_before_deploy(db):
	"""移行の後に古いコードが記録・取り消しした支払いを取り込み、もう一度実行しても増やさない"""
	register_pre_member("1", "P")
	_old_code_records(db, "1", "before")
	assert script.run(apply=True)["payments_added"] == 1
	assert is_paid_invitation("1")

	_old_code_cancels(db, "1")
	_old_code_records(db, "1", "after")
	_old_code_records(db, "2", "canceled at once")
	_old_code_cancels(db, "2")
	result = script.run(apply=True)
	assert (result["payments_added"], result["payments_voided"]) == (2, 1)
	assert _query(db, PAYMENTS) == [
		("1", "before", "999", "999", "old"), ("1", "after", "999", None, None), ("2", "canceled at once", "999", "999", "old"),
	]

	# 新しいコードで取り消した支払いは、旧テーブルに行が残っていても復活しない
	cancel_paid_invitation("1", "new", RECORDER, AUDIT)
	assert set(script.run(apply=True).values()) == {0}
	assert not is_paid_invitation("1")


def test_record_cancel_and_record_again(db):
	register_pre_member("1", "P")
	save_guild_members([{"user_id": "1", "username": "sample"}, {"user_id": "999", "username": "admin"}])
	register_paid_invitation("1", "first", "999", AUDIT)
	with pytest.raises(PaymentRecordError) as error:
		register_paid_invitation("1", "twice", "998", AUDIT)
	assert error.value.code == "already_recorded"
	assert [m["is_paid"] for m in get_pre_member_list_with_users()] == [True]

	cancel_paid_invitation("1", "mistake", RECORDER, AUDIT)
	assert [m["is_paid"] for m in get_pre_member_list_with_users()] == [False]
	register_paid_invitation("1", "second", "998", AUDIT)

	assert _query(db, PAYMENTS) == [("1", "first", "999", "999", "mistake"), ("1", "second", "998", None, None)]
	history = get_paid_invitation_history("1", RECORDER)
	assert history["can_cancel"] is False
	assert [(h["action"], h["note"], h["reason"], h["actor_name"]) for h in history["history"]] == [
		("recorded", "second", None, None), ("canceled", "first", "mistake", "admin"), ("recorded", "first", None, "admin"),
	]
	assert get_paid_invitation_history("1", {"998"})["can_cancel"] is True


def test_joined_member_cannot_cancel(db):
	register_pre_member("1", "P")
	add_to_member_list("1", "999", "memo", AUDIT)
	assert _query(db, PAYMENTS) == [("1", "memo", "999", None, None)]
	assert get_paid_invitation_history("1", RECORDER)["can_cancel"] is False
	with pytest.raises(PaymentRecordError) as error:
		cancel_paid_invitation("1", "mistake", RECORDER, AUDIT)
	assert error.value.code == "already_joined"


def test_payment_belongs_to_person_of_sub_account(db):
	"""サブアカウント名義の支払いは持ち主のもの。外しても持ち主に残り、もう一度サブアカウントにできる"""
	_query(db, "INSERT INTO user_memberships (discord_id, membership_type, owner_discord_id) VALUES ('1', 'member', NULL), ('2', 'sub_user', '1')")
	_query(db, f"INSERT INTO role_member_assignments VALUES ('{MEMBER}', '1'), ('{SUB}', '2')")
	_old_code_records(db, "2", "by sub")
	script.run(apply=True)
	assert (is_paid_invitation("1"), is_paid_invitation("2")) == (True, True)

	_save({SUB: _remove("2")})
	assert (is_paid_invitation("1"), is_paid_invitation("2")) == (True, False)
	assert _accounts(db)["2"] == ("main", None, "none")

	_save({SUB: _add("2")}, {"2": "1"})
	assert _query(db, PAYMENTS) == [("1+2", "by sub", "999", None, None)]


def test_canceled_payment_moves_to_owner(db):
	_save({MEMBER: _add("1")})
	register_pre_member("2", "P")
	register_paid_invitation("2", "wrong", "999", AUDIT)
	cancel_paid_invitation("2", "mistake", RECORDER, AUDIT)
	create_invite("1", "hash")

	register_sub_account("hash", "2", AUDIT)

	assert _people(db) == (1, 0)
	assert _query(db, PAYMENTS) == [("1+2", "wrong", "999", "999", "mistake")]


def test_dev_role_switcher_switches_payment(db):
	for is_paid in (True, True, False):
		_switch_with_cli(db, "1", "pre_member+paid" if is_paid else "pre_member")
		assert is_paid_invitation("1") is is_paid
	assert _query(db, "SELECT count(*), count(voided_at) FROM payments") == [(1, 1)]  # 2 回目の支払い済みでは変えない（#471）


def test_dev_role_switcher_keeps_payment_of_owner(db):
	_save({MEMBER: _add("1"), SUB: _add("2")}, {"2": "1"})
	register_paid_invitation("1", None, "999", AUDIT)
	_switch_with_cli(db, "2", "pre_member")
	assert (is_paid_invitation("1"), is_paid_invitation("2")) == (True, False)
