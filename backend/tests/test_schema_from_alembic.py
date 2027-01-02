"""Alembic だけで DB を構築できることを、実際の PostgreSQL で確かめるテスト（#361）

MIGRATION_TEST_DATABASE_URL（データベースを作成できるユーザーの接続先）があるときだけ実行する。
接続先の DB には触れず、同じサーバーに一時的な DB を作って使い、終わったら消す。
"""

import os
import subprocess
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest

from app.core.exceptions import YearEndError
from app.db import connection, year_end_repository
from app.db.audit_repository import OP_YEAR_END_APPLY, AuditContext
from app.db.guild_repository import fetch_guild_members, save_guild_members
from app.db.manifest_repository import fetch_manifest, update_role_id
from app.db.membership_repository import cleanup_expired_pre_members, get_pre_member_list_with_users
from app.db.student_repository import upsert_student_profile_and_promote
from app.db.year_end_repository import count_pending_leaves, get_own_answer, save_own_answer
from app.scripts import sync_people

BACKEND_DIR = Path(__file__).resolve().parent.parent
SERVER_URL = os.getenv("MIGRATION_TEST_DATABASE_URL", "")

pytestmark = pytest.mark.skipif(not SERVER_URL, reason="MIGRATION_TEST_DATABASE_URL が未設定")

# 列を追加するときは、マイグレーションと合わせてここも更新する
EXPECTED_COLUMNS = {
	"role_categories": "id name display_order is_collapsed permissions is_restricted",
	"role_manifests": "role_id name color hoist mentionable permissions position category_id is_managed_by_app is_our_bot updated_at is_locked",
	"role_push_baselines": "role_id name color hoist mentionable permissions pushed_at",
	"role_member_assignments": "role_id user_id",
	"role_audit_logs": "id occurred_at request_id operation system target_type target_id action before after actor_sub actor_discord_id",
	"users": "id user_id discord_id created_at updated_at",
	"user_memberships": "discord_id membership_type assigned_by assigned_at created_at owner_discord_id",
	"sub_account_invites": "id token_hash issuer_discord_id expires_at used_at used_by_discord_id created_at",
	"paid_invitations": "id discord_id user_id note expires_at assigned_by assigned_at created_at",
	"guild_members": "user_id username display_name avatar updated_at",
	"student_profiles": (
		"id discord_id student_number name furigana department gender phone email_aoyama email_verified email_verified_at "
		"otp_verified otp_verified_at profile_submitted_at updated_at created_at grade person_id"
	),
	"join_requests": "id email name form_type status metadata created_at updated_at discord_id discord_linked_at link_token_hash link_token_expires_at person_id student_id department src pending_application",
	"otp_codes": "id join_request_id code_hash expires_at verified_at attempt_count created_at",
	"otp_records": "id discord_id email_aoyama code attempt_count verified verified_at expires_at created_at",
	"role_assignments": "role_id discord_id",
	"dev_trial_snapshots": "discord_id guild_id discord_role_ids records created_at",
	"email_verifications": "id join_request_id person_id email code_hash attempt_count expires_at verified_at created_at",
	"member_survey_responses": (
		"id profile_id student_number join_request_id digitart_channels digitart_channels_other circle_search_channels "
		"circle_search_other discord_invite_source discord_invite_other interested_fields interested_fields_other motivations "
		"motivations_other raw_payload created_at updated_at survey_version match_method answers person_id"
	),
	"pre_member_removal_log": "id discord_id source_flow expired_at removed_at reason created_at",
	"year_end_rounds": "fiscal_year closes_on started_by started_at notice_message_id question_message_id posting_at",
	"year_end_responses": (
		"fiscal_year discord_id kind grade_before answer after_leaving answered_at answer_before_leave answered_at_before_leave "
		"applied_at"
	),
	"people": "id created_at withdrawn_at",
	"discord_accounts": "discord_id person_id account_type is_admin username display_name avatar joined_at left_at updated_at",
	"memberships": "id person_id status source granted_by started_at expires_at ended_at end_reason",
	"account_app_roles": "discord_id app_role",
	"payments": "id person_id note recorded_by recorded_at voided_by voided_at void_reason",
	"alembic_version": "version_num",
	"v_users_with_app_role": "id user_id discord_id app_role created_at updated_at",
}

# #361 より前に init_db() が作っていたもののうち、0009 までの Alembic にないもの。
# user_memberships の外部キーは、さらに古い定義に含まれていたもの
LEGACY_INIT_DB = """
ALTER TABLE role_categories ADD COLUMN permissions BIGINT DEFAULT 0;
ALTER TABLE role_categories ADD COLUMN is_restricted BOOLEAN DEFAULT FALSE;
ALTER TABLE role_manifests ADD COLUMN is_our_bot BOOLEAN DEFAULT FALSE;
CREATE TABLE users (
	id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT, user_id TEXT UNIQUE NOT NULL, discord_id TEXT UNIQUE,
	created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE paid_invitations (
	id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT, discord_id TEXT UNIQUE NOT NULL, user_id TEXT, note TEXT,
	expires_at TIMESTAMPTZ, assigned_by TEXT, assigned_at TIMESTAMPTZ DEFAULT now(), created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE guild_members (
	user_id TEXT PRIMARY KEY, username TEXT NOT NULL, display_name TEXT, avatar TEXT, updated_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE user_memberships (
	discord_id TEXT NOT NULL REFERENCES guild_members(user_id) ON DELETE CASCADE,
	membership_type TEXT NOT NULL CHECK (membership_type IN ('member', 'admin', 'pre_member', 'obog', 'sub_user')),
	assigned_by TEXT, assigned_at TIMESTAMPTZ DEFAULT now(), created_at TIMESTAMPTZ DEFAULT now(),
	PRIMARY KEY (discord_id, membership_type)
);
CREATE INDEX idx_user_memberships_discord_id ON user_memberships (discord_id);
CREATE INDEX idx_user_memberships_membership_type ON user_memberships (membership_type);
CREATE TABLE role_member_assignments (role_id TEXT NOT NULL, user_id TEXT NOT NULL, PRIMARY KEY (role_id, user_id));
CREATE VIEW v_users_with_app_role AS
	SELECT u.id, u.user_id, u.discord_id, 'none'::TEXT AS app_role, u.created_at, u.updated_at FROM users u;
"""

# 本番と開発環境に共通する構造（2026-12-24 に確認）のうち、Alembic と異なるもの。
# Alembic にない旧テーブルも残っている（ここでは、ほかのテーブルを参照する role_assignments だけを再現する。空で、0026 で作り直す）
DEPLOYED_DIFFERENCES = """
ALTER TABLE role_categories
	ALTER display_order DROP NOT NULL, ALTER is_collapsed DROP NOT NULL, ADD permissions BIGINT DEFAULT 0,
	ADD is_restricted BOOLEAN NOT NULL DEFAULT TRUE, ADD created_at TIMESTAMPTZ DEFAULT now();
ALTER TABLE role_manifests
	ALTER color DROP NOT NULL, ALTER hoist DROP NOT NULL, ALTER mentionable DROP NOT NULL, ALTER permissions DROP NOT NULL,
	ALTER is_managed_by_app DROP NOT NULL, ALTER updated_at DROP NOT NULL, ADD is_our_bot BOOLEAN DEFAULT FALSE;
CREATE INDEX idx_role_manifests_category ON role_manifests (category_id);
CREATE TABLE users (
	id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT, user_id TEXT UNIQUE NOT NULL, discord_id TEXT UNIQUE,
	created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_users_user_id ON users (user_id);
CREATE TABLE paid_invitations (
	id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT, discord_id TEXT UNIQUE NOT NULL, user_id TEXT, note TEXT,
	expires_at TIMESTAMPTZ, assigned_by TEXT NOT NULL, assigned_at TIMESTAMPTZ DEFAULT now(), created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE guild_members (
	user_id TEXT PRIMARY KEY, username TEXT NOT NULL, display_name TEXT, avatar TEXT, updated_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE user_memberships (
	discord_id TEXT NOT NULL,
	membership_type TEXT NOT NULL CHECK (membership_type IN ('member', 'admin', 'pre_member', 'obog', 'sub_user')),
	assigned_by TEXT, assigned_at TIMESTAMPTZ DEFAULT now(), created_at TIMESTAMPTZ DEFAULT now(),
	PRIMARY KEY (discord_id, membership_type)
);
CREATE INDEX idx_user_memberships_discord_id ON user_memberships (discord_id);
CREATE INDEX idx_user_memberships_membership_type ON user_memberships (membership_type);
CREATE TABLE role_member_assignments (role_id TEXT NOT NULL, user_id TEXT NOT NULL, PRIMARY KEY (role_id, user_id));
CREATE TABLE role_assignments (
	user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
	role_id TEXT NOT NULL REFERENCES role_manifests(role_id) ON DELETE CASCADE,
	assigned_by TEXT, assigned_at TIMESTAMPTZ DEFAULT now(), source TEXT DEFAULT 'self', PRIMARY KEY (user_id, role_id)
);
CREATE VIEW v_users_with_app_role WITH (security_invoker = on) AS
	SELECT u.id, u.user_id, u.discord_id,
		CASE WHEN EXISTS (SELECT 1 FROM user_memberships WHERE discord_id = u.discord_id AND membership_type = 'member')
			THEN 'member' ELSE 'none' END AS app_role,
		u.created_at, u.updated_at
	FROM users u;
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE paid_invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE guild_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE role_member_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE role_assignments ENABLE ROW LEVEL SECURITY;
"""

SAMPLE_ROWS = """
INSERT INTO role_categories (id, name, permissions, is_restricted) VALUES ('c1', '学年', 8, FALSE);
INSERT INTO role_manifests (role_id, name, position, category_id, is_our_bot) VALUES ('r1', 'role', 1, 'c1', TRUE);
INSERT INTO users (user_id, discord_id) VALUES ('u1', '100');
INSERT INTO guild_members (user_id, username) VALUES ('100', 'sample');
INSERT INTO user_memberships (discord_id, membership_type) VALUES ('100', 'sub_user');
INSERT INTO paid_invitations (discord_id, assigned_by) VALUES ('100', 'sample');
INSERT INTO role_member_assignments VALUES ('r1', '100');
"""
VIEW_DEFINITION = "SELECT pg_get_viewdef('v_users_with_app_role'::regclass)"
SAMPLE_TABLES = [
	"role_categories", "role_manifests", "users", "guild_members",
	"user_memberships", "paid_invitations", "role_member_assignments",
]
# downgrade base で 0001 が消すテーブル以外（0010 の対象）
KEPT_TABLES = SAMPLE_TABLES[2:]


def _server_execute(sql):
	conn = psycopg.connect(SERVER_URL)
	conn.autocommit = True
	try:
		with conn.cursor() as cur:
			cur.execute(sql)
	finally:
		conn.close()


@contextmanager
def _temporary_db():
	name = f"migration_test_{uuid.uuid4().hex}"
	_server_execute(f"CREATE DATABASE {name}")
	try:
		yield urlsplit(SERVER_URL)._replace(path=f"/{name}").geturl()
	finally:
		_server_execute(f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture
def db_url():
	with _temporary_db() as url:
		yield url


@pytest.fixture(scope="module")
def migrated_db_url():
	"""upgrade head 済みの DB。モジュール内で共有するため、テストは変更をコミットしない"""
	with _temporary_db() as url:
		_alembic(url, "upgrade", "head")
		yield url


def _run_alembic(db_url, *args):
	# -P: backend/alembic ディレクトリが alembic パッケージを隠さないよう、カレントディレクトリを検索対象に入れない
	return subprocess.run(
		[sys.executable, "-P", "-m", "alembic", *args],
		cwd=BACKEND_DIR,
		env={**os.environ, "DATABASE_URL": db_url, "PYTHONUTF8": "1"},
		capture_output=True,
		text=True,
		encoding="utf-8",
	)


def _alembic(db_url, *args):
	result = _run_alembic(db_url, *args)
	assert result.returncode == 0, result.stderr


def _query(db_url, sql):
	conn = psycopg.connect(db_url)
	try:
		with conn, conn.cursor() as cur:
			cur.execute(sql)
			return cur.fetchall() if cur.description else []
	finally:
		conn.close()


def _columns(db_url):
	return _query(
		db_url,
		"""
		SELECT table_name, column_name, data_type, is_nullable, column_default
		FROM information_schema.columns WHERE table_schema = 'public' ORDER BY table_name, column_name
		""",
	)


def _constraints_and_indexes(db_url):
	return _query(
		db_url,
		"""
		SELECT conrelid::regclass::text, pg_get_constraintdef(oid) FROM pg_constraint
		WHERE connamespace = 'public'::regnamespace
		UNION ALL
		SELECT tablename, indexdef FROM pg_indexes WHERE schemaname = 'public'
		ORDER BY 1, 2
		""",
	)


def _rows(db_url, tables, columns=None):
	"""テーブル -> 全行。columns（_table_columns の戻り値）を渡すと、その列だけを読む。"""
	columns = columns or _table_columns(db_url, tables)
	return {table: _query(db_url, f"SELECT {', '.join(columns[table])} FROM {table}") for table in tables}


def _table_columns(db_url, tables):
	return {
		table: [row[0] for row in _query(
			db_url,
			f"SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = '{table}' ORDER BY ordinal_position",
		)]
		for table in tables
	}


def _tables_without_rls(db_url):
	return _query(
		db_url,
		"SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p') AND NOT relrowsecurity",
	)


def _view_options(db_url):
	return _query(db_url, "SELECT reloptions FROM pg_class WHERE oid = 'v_users_with_app_role'::regclass")[0][0]


def test_empty_db_gets_all_tables_columns_and_view(db_url):
	_alembic(db_url, "upgrade", "head")

	actual = {}
	for table, column, *_ in _columns(db_url):
		actual.setdefault(table, set()).add(column)
	assert actual == {table: set(columns.split()) for table, columns in EXPECTED_COLUMNS.items()}
	assert _tables_without_rls(db_url) == []
	assert _view_options(db_url) == ["security_invoker=on"]


def test_backend_works_on_db_built_by_alembic(db_url, monkeypatch):
	_alembic(db_url, "upgrade", "head")
	_query(
		db_url,
		"""
		INSERT INTO role_categories (id, name) VALUES ('c1', 'category');
		INSERT INTO role_manifests (role_id, name, position, category_id) VALUES ('r1', 'role', 1, 'c1');
		INSERT INTO user_memberships (discord_id, membership_type, assigned_by, assigned_at)
		VALUES ('100', 'pre_member', 'P', '2020-04-01');
		""",
	)
	connection.dispose_pool()
	monkeypatch.setattr(connection, "DATABASE_URL", db_url)
	try:
		manifest = fetch_manifest()
		save_guild_members([{"user_id": "100", "username": "sample"}])
		members = fetch_guild_members()
		cleanup = cleanup_expired_pre_members()
	finally:
		connection.dispose_pool()

	assert [c["is_restricted"] for c in manifest["categories"]] == [False]
	assert [r["is_our_bot"] for r in manifest["roles"]] == [False]
	assert len(members) == 1
	assert cleanup == {"removed": 1}
	assert _query(db_url, "SELECT discord_id, source_flow FROM pre_member_removal_log") == [("100", "P")]


def test_member_list_uses_saved_discord_names(db_url, monkeypatch):
	"""Discord の名前は、最後の同期で保存した値を使う。抜けた人の名前も残る（#453）"""
	_alembic(db_url, "upgrade", "head")
	_query(db_url, "INSERT INTO user_memberships (discord_id, membership_type) SELECT i, 'pre_member' FROM unnest(ARRAY['1', '2', '3']) AS i")
	connection.dispose_pool()
	monkeypatch.setattr(connection, "DATABASE_URL", db_url)
	first = {"user_id": "1", "username": "user_1", "display_name": "見本 一"}
	try:
		sync_people.run(apply=True)
		save_guild_members([
			{**first, "joined_at": "2026-04-01T00:00:00+00:00"},
			{"user_id": "2", "username": "user_2", "display_name": "見本 二", "joined_at": "2026-04-01T00:00:00+00:00"},
		])
		save_guild_members([{**first, "display_name": "変更後", "joined_at": "2026-04-01T00:00:00+00:00"}])
		members = get_pre_member_list_with_users()
	finally:
		connection.dispose_pool()

	assert {m["discord_id"]: (m["discord_username"], m["discord_display_name"], m["has_left"]) for m in members} == {
		"1": ("user_1", "変更後", False),
		"2": ("user_2", "見本 二", True),
		"3": (None, None, False),
	}


def test_member_list_prefers_profile_only_for_joined_members(db_url, monkeypatch):
	"""本入会を終えた人だけ、氏名と学生番号をプロフィールから取る（#422）"""
	_alembic(db_url, "upgrade", "head")
	_query(
		db_url,
		"""
		INSERT INTO user_memberships (discord_id, membership_type, assigned_at) VALUES
			('1', 'member', now()), ('2', 'member', now()), ('3', 'pre_member', now());
		INSERT INTO join_requests (id, name, email, form_type, discord_id) VALUES
			('j1', '申請 一', 'sample@example.com', 'prospective-student', '1'),
			('j2', '申請 二', 'aa125002@aoyama.ac.jp', 'aoyama-student', '2'),
			('j3', '申請 三', 'aa125003@aoyama.ac.jp', 'aoyama-student', '3');
		INSERT INTO student_profiles (id, discord_id, student_number, name, furigana, department, phone) VALUES
			('p1', '1', '1A125901', '登録 一', '', '', ''),
			('p3', '3', '1A125903', '登録 三', '', '', '');
		""",
	)
	connection.dispose_pool()
	monkeypatch.setattr(connection, "DATABASE_URL", db_url)
	try:
		sync_people.run(apply=True)
		members = get_pre_member_list_with_users(include_joined=True)
	finally:
		connection.dispose_pool()

	assert {m["discord_id"]: (m["name"], m["student_number"]) for m in members} == {
		"1": ("登録 一", "1A125901"),
		"2": ("申請 二", "1A125002"),
		"3": ("申請 三", "1A125003"),
	}


@pytest.mark.parametrize(
	("memberships", "expected"),
	[
		([], "none"),
		(["pre_member"], "pre_member"),
		(["pre_member", "obog"], "obog"),
		(["obog", "sub_user"], "member"),
		(["member", "admin"], "admin"),
	],
)
def test_view_resolves_app_role(migrated_db_url, memberships, expected):
	conn = psycopg.connect(migrated_db_url)
	try:
		with conn.cursor() as cur:
			cur.execute("INSERT INTO users (user_id, discord_id) VALUES ('u1', '100')")
			for membership in memberships:
				cur.execute("INSERT INTO user_memberships (discord_id, membership_type) VALUES ('100', %s)", (membership,))
			cur.execute("SELECT app_role FROM v_users_with_app_role")
			assert cur.fetchall() == [(expected,)]
	finally:
		# コミットせずに閉じ、同じ DB を使う次のケースに残さない
		conn.close()


def test_existing_db_keeps_data_and_matches_fresh_db(db_url, migrated_db_url):
	"""init_db() で作られたテーブルがある DBに適用しても、失敗せずデータが変わらない"""
	_alembic(db_url, "upgrade", "0009_member_survey_answers")
	_query(db_url, LEGACY_INIT_DB + SAMPLE_ROWS)
	# 新しい列の追加は許し、元からある列の値が変わらないことを確かめる
	columns = _table_columns(db_url, SAMPLE_TABLES)
	rows = _rows(db_url, SAMPLE_TABLES)

	_alembic(db_url, "upgrade", "head")

	assert _rows(db_url, SAMPLE_TABLES, columns) == rows
	assert _columns(db_url) == _columns(migrated_db_url)
	assert _constraints_and_indexes(db_url) == _constraints_and_indexes(migrated_db_url)
	assert _tables_without_rls(db_url) == []
	assert _query(db_url, VIEW_DEFINITION) == _query(migrated_db_url, VIEW_DEFINITION)
	assert _view_options(db_url) == ["security_invoker=on"]


@pytest.mark.parametrize(
	("discord_id", "membership_type", "owner", "allowed"),
	[
		("2", "sub_user", "'1'", True),
		("2", "sub_user", "NULL", True),
		("2", "member", "'1'", False),  # 対応を持てるのは sub_user の行だけ
		("2", "sub_user", "'2'", False),  # 自分自身は持ち主にできない
	],
)
def test_owner_is_limited_to_sub_user(migrated_db_url, discord_id, membership_type, owner, allowed):
	sql = (
		"INSERT INTO user_memberships (discord_id, membership_type, owner_discord_id) "
		f"VALUES ('{discord_id}', '{membership_type}', {owner})"
	)
	conn = psycopg.connect(migrated_db_url)
	try:
		with conn.cursor() as cur:
			if allowed:
				cur.execute(sql)
			else:
				with pytest.raises(psycopg.errors.CheckViolation):
					cur.execute(sql)
	finally:
		conn.rollback()
		conn.close()


@pytest.mark.parametrize(
	("structure", "recorded", "needs_stamp"),
	[
		pytest.param("0009_member_survey_answers", "0009_member_survey_answers", False, id="production"),
		# 構造は 0007 相当だが、alembic_version は 0003 のまま
		pytest.param("0007_add_role_audit_logs", "0003_add_student_registration", True, id="development"),
	],
)
def test_deployed_structure_can_be_upgraded(db_url, migrated_db_url, structure, recorded, needs_stamp):
	"""本番・開発環境と同じ構造に docs/backend.md の手順で適用しても、失敗せずデータが変わらない"""
	tables = SAMPLE_TABLES
	_alembic(db_url, "upgrade", structure)
	_query(db_url, f"UPDATE alembic_version SET version_num = '{recorded}'")
	_query(db_url, DEPLOYED_DIFFERENCES + SAMPLE_ROWS)
	columns = _table_columns(db_url, tables)
	rows = _rows(db_url, tables)

	if needs_stamp:
		_alembic(db_url, "stamp", structure)
	_alembic(db_url, "upgrade", "head")

	assert _rows(db_url, tables, columns) == rows
	missing = {row[:2] for row in _columns(migrated_db_url)} - {row[:2] for row in _columns(db_url)}
	assert missing == set()
	assert _tables_without_rls(db_url) == []
	assert _query(db_url, VIEW_DEFINITION) == _query(migrated_db_url, VIEW_DEFINITION)
	assert _view_options(db_url) == ["security_invoker=on"]


def test_old_role_assignments_with_rows_is_not_dropped(db_url):
	"""使っていないはずの旧テーブルに行があれば、消さずに中止する（#369）"""
	_alembic(db_url, "upgrade", "0025_email_verifications")
	_query(db_url, "CREATE TABLE role_assignments (user_id TEXT, role_id TEXT); INSERT INTO role_assignments VALUES ('u1', 'r1')")
	result = _run_alembic(db_url, "upgrade", "head")
	assert result.returncode != 0 and "role_assignments is not empty" in result.stdout + result.stderr
	assert _query(db_url, "SELECT * FROM role_assignments") == [("u1", "r1")]
	assert _query(db_url, "SELECT version_num FROM alembic_version") == [("0025_email_verifications",)]


def test_downgrade_keeps_consolidated_tables_and_can_be_reapplied(db_url):
	_alembic(db_url, "upgrade", "0010_consolidate_schema")
	_query(db_url, SAMPLE_ROWS)
	columns = _table_columns(db_url, KEPT_TABLES)
	rows = _rows(db_url, KEPT_TABLES)
	_alembic(db_url, "upgrade", "head")

	_alembic(db_url, "downgrade", "base")
	assert _rows(db_url, KEPT_TABLES, columns) == rows

	_alembic(db_url, "upgrade", "head")
	assert _rows(db_url, KEPT_TABLES, columns) == rows
	assert _tables_without_rls(db_url) == []


def test_check_heads_output_used_by_deploy_script(db_url):
	"""check-migrations.sh（#381）が見分けに使う、alembic の終了コードと文言"""
	_alembic(db_url, "upgrade", "0009_member_survey_answers")
	pending = _run_alembic(db_url, "current", "--check-heads")
	_alembic(db_url, "upgrade", "head")
	applied = _run_alembic(db_url, "current", "--check-heads")
	_query(db_url, "UPDATE alembic_version SET version_num = '9999_future'")
	newer_check = _run_alembic(db_url, "current", "--check-heads")
	newer = _run_alembic(db_url, "current")

	assert pending.returncode != 0
	assert "Database is not on all head revisions" in pending.stdout + pending.stderr
	assert applied.returncode == 0
	assert newer_check.returncode != 0
	assert "Can't locate revision identified by" in newer.stdout + newer.stderr


@pytest.mark.parametrize(("unmanageable", "graduate_roles", "grade_up_roles"), [
	pytest.param(frozenset(), "dep,ob", "104,dep,m1,m2", id="all manageable"),
	# B4 のロールを Bot が操作できないときは、外さず、進級した人の B3 も残す（#418）
	pytest.param(frozenset({"104"}), "104,dep,ob", "103,dep,m1,m2", id="unmanageable grade role"),
])
def test_year_end_apply_changes_only_confirmed_members(db_url, monkeypatch, unmanageable, graduate_roles, grade_up_roles):
	"""進級・卒業の一括反映（#358）。会員種別・割当・学年・監査ログを、実際の DB で確認する"""
	for name, value in {
		"MEMBER_ROLE_IDS": "m1,m2", "OBOG_ROLE_IDS": "ob", "SUB_USER_ROLE_IDS": "sub", "PRE_MEMBER_ROLE_ID": "pre",
	}.items():
		monkeypatch.setenv(name, value)
	_alembic(db_url, "upgrade", "head")
	# Discord ID -> (学年, 回答)。5 はロールの割当がない人（会員種別の行だけがある）
	people = {"1": (4, "graduate"), "2": (4, None), "3": (3, None), "4": (3, "stay"), "5": (4, "graduate")}
	_query(db_url, "INSERT INTO role_manifests (role_id, name, position) SELECT r, r, 1 FROM unnest(ARRAY['m1','m2','ob','dep']) r")
	_query(db_url, """
		INSERT INTO role_categories (id, name) VALUES ('c1', '学年');
		INSERT INTO role_manifests (role_id, name, category_id, position) VALUES ('103', 'B3', 'c1', 1), ('104', 'B4', 'c1', 1);
	""")
	for discord_id, (grade, _) in people.items():
		_query(db_url, f"""
			INSERT INTO user_memberships (discord_id, membership_type) VALUES ('{discord_id}', 'member');
			INSERT INTO student_profiles (id, discord_id, student_number, name, furigana, department, gender, phone, email_aoyama, grade)
			VALUES ('p{discord_id}', '{discord_id}', '1A12{7 - grade}00{discord_id}', '', '', '', '', '', '{discord_id}', {grade});
		""")
		if discord_id != "5":
			_query(db_url, f"INSERT INTO role_member_assignments SELECT r, '{discord_id}' FROM unnest(ARRAY['m1','m2','dep','10{grade}']) r")
	audit = AuditContext("req", "sub", "100", OP_YEAR_END_APPLY)

	connection.dispose_pool()
	monkeypatch.setattr(connection, "DATABASE_URL", db_url)
	try:
		sync_people.run(apply=True)
		year_end_repository.start_round(2026, date(2999, 1, 1), "100")
		for discord_id, (_, answer) in people.items():
			if answer:
				_query(db_url, f"UPDATE year_end_responses SET answer = '{answer}', answered_at = now() WHERE discord_id = '{discord_id}'")
		_query(db_url, "UPDATE year_end_rounds SET closes_on = '2000-01-01'")
		token = year_end_repository.get_overview(2026)["plan_token"]

		# 確認した後に内容が変わったら、何も変えない
		_query(db_url, "UPDATE student_profiles SET grade = 4 WHERE discord_id = '3'")
		with pytest.raises(YearEndError):
			year_end_repository.apply_round(2026, token, audit)
		assert _query(db_url, "SELECT count(*) FROM role_audit_logs") == [(0,)]
		_query(db_url, "UPDATE student_profiles SET grade = 3 WHERE discord_id = '3'")

		assert year_end_repository.apply_round(2026, token, audit, unmanageable) == {"obog": 2, "grade_up": 1}
		# 2 回目は、だれも変わらない
		token = year_end_repository.get_overview(2026)["plan_token"]
		assert year_end_repository.apply_round(2026, token, audit) == {"obog": 0, "grade_up": 0}
	finally:
		connection.dispose_pool()

	assert _query(db_url, "SELECT discord_id, membership_type FROM user_memberships ORDER BY 1") == [
		("1", "obog"), ("2", "member"), ("3", "member"), ("4", "member"), ("5", "obog"),
	]
	assert _query(db_url, "SELECT discord_id, grade FROM student_profiles ORDER BY 1") == [
		("1", 4), ("2", 4), ("3", 4), ("4", 3), ("5", 4),
	]
	assert _query(db_url, "SELECT user_id, string_agg(role_id, ',' ORDER BY role_id) FROM role_member_assignments GROUP BY 1 ORDER BY 1") == [
		("1", graduate_roles), ("2", "104,dep,m1,m2"), ("3", grade_up_roles), ("4", "103,dep,m1,m2"), ("5", "ob"),
	]
	assert _query(db_url, "SELECT target_id, before, after FROM role_audit_logs WHERE target_type = 'student_profile'") == [
		("3", {"grade": 3}, {"grade": 4}),
	]


def test_profile_save_keeps_grade_set_at_the_same_time(db_url, monkeypatch):
	"""学年を送らない保存が、同時に設定された学年を古い値に戻さない（#350）"""
	_alembic(db_url, "upgrade", "head")
	_query(
		db_url,
		"""
		INSERT INTO student_profiles
		(id, discord_id, student_number, name, furigana, department, phone, email_aoyama)
		VALUES ('p1', '100', '1A124001', '見本 太郎', 'ミホン タロウ', '見本学部', '0', 'a@example.com')
		""",
	)
	results = []

	def save():
		results.append(upsert_student_profile_and_promote(
			"unused", "100", "1A124001", "見本 次郎", "ミホン ジロウ", "見本学部", None, "0",
			"a@example.com", [], False, sub_user_role_ids=[],
		))

	connection.dispose_pool()
	monkeypatch.setattr(connection, "DATABASE_URL", db_url)
	other = psycopg.connect(db_url)
	thread = threading.Thread(target=save, daemon=True)
	try:
		# set_student_grades --apply が学年を設定し、コミットする前に、プロフィールを保存する
		with other.cursor() as cur:
			cur.execute("UPDATE student_profiles SET grade = 3 WHERE id = 'p1' AND grade IS NULL")
		thread.start()
		deadline = time.monotonic() + 10
		while _query(db_url, "SELECT count(*) FROM pg_locks WHERE NOT granted") == [(0,)]:
			assert time.monotonic() < deadline, "保存がロックを待っていない"
			time.sleep(0.05)
		other.commit()
		thread.join(10)
	finally:
		other.close()
		connection.dispose_pool()

	assert [r.grade for r in results] == [3]
	assert _query(db_url, "SELECT name, grade FROM student_profiles") == [("見本 次郎", 3)]


def test_department_roles_follow_replaced_role_ids(db_url, monkeypatch):
	"""学部学科のロールは「学部学科」カテゴリの名前で引くため、push がロール ID を置き換えても付け外しできる（#351）"""
	_alembic(db_url, "upgrade", "head")
	_query(
		db_url,
		"""
		INSERT INTO role_categories (id, name) VALUES ('c1', '学部学科'), ('c2', 'その他');
		INSERT INTO role_manifests (role_id, name, category_id, position)
		VALUES ('11', '文学部', 'c1', 1), ('12', '理工-情報テクノロジー', 'c1', 2), ('13', '文学部', 'c2', 3);
		INSERT INTO role_member_assignments (role_id, user_id) VALUES ('12', '100'), ('13', '100');
		""",
	)

	def save(department):
		upsert_student_profile_and_promote(
			"p1", "100", "1A124001", "見本 太郎", "ミホン タロウ", department, None, "0",
			"a@example.com", [], False, sub_user_role_ids=[],
		)
		return _query(db_url, "SELECT role_id FROM role_member_assignments ORDER BY 1")

	connection.dispose_pool()
	monkeypatch.setattr(connection, "DATABASE_URL", db_url)
	try:
		assert save("文学部 英米文学科") == [("11",), ("13",)]
		update_role_id("12", "22")
		assert save("理工学部 情報テクノロジー学科") == [("13",), ("22",)]
	finally:
		connection.dispose_pool()


def test_grade_roles_follow_replaced_role_ids(db_url, monkeypatch):
	"""学年のロールも「学年」カテゴリの名前で引くため、push がロール ID を置き換えても付け外しできる（#352）"""
	_alembic(db_url, "upgrade", "head")
	_query(
		db_url,
		"""
		INSERT INTO role_categories (id, name) VALUES ('c1', '学年'), ('c2', 'その他');
		INSERT INTO role_manifests (role_id, name, category_id, position)
		VALUES ('11', 'B1', 'c1', 1), ('12', 'B2', 'c1', 2), ('13', 'B1', 'c2', 3);
		INSERT INTO user_memberships (discord_id, membership_type) VALUES ('100', 'member');
		INSERT INTO role_member_assignments (role_id, user_id) VALUES ('13', '100');
		""",
	)

	def save(grade):
		upsert_student_profile_and_promote(
			"p1", "100", "1A124001", "見本 太郎", "ミホン タロウ", "見本学部", None, "0",
			"a@example.com", [], False, sub_user_role_ids=[], grade=grade, grade_specified=True,
		)
		return _query(db_url, "SELECT role_id FROM role_member_assignments ORDER BY 1")

	connection.dispose_pool()
	monkeypatch.setattr(connection, "DATABASE_URL", db_url)
	try:
		assert save(1) == [("11",), ("13",)]
		update_role_id("11", "21")
		assert save(2) == [("12",), ("13",)]
		update_role_id("12", "22")
		assert save(1) == [("13",), ("21",)]
		_query(db_url, "UPDATE user_memberships SET membership_type = 'obog'")
		assert save(None) == [("13",)]
	finally:
		connection.dispose_pool()


@pytest.fixture
def year_end_db(db_url, monkeypatch):
	"""会員 100 がいて、2026 年度の確認を締め切った DB"""
	_alembic(db_url, "upgrade", "head")
	_query(
		db_url,
		"""
		INSERT INTO user_memberships (discord_id, membership_type) VALUES ('100', 'member');
		INSERT INTO year_end_rounds (fiscal_year, closes_on) VALUES (2026, '2000-01-01');
		INSERT INTO year_end_responses (fiscal_year, discord_id, kind) VALUES (2026, '100', 'continuing');
		""",
	)
	connection.dispose_pool()
	monkeypatch.setattr(connection, "DATABASE_URL", db_url)
	sync_people.run(apply=True)
	yield db_url
	connection.dispose_pool()


def test_leave_can_be_cancelled_after_fiscal_year_changes(year_end_db):
	"""前の年度に出した退学・転出を、年度が変わった後も本人が変更・取り消しでき、二重に数えない（#357）"""
	assert save_own_answer(2026, 2026, "100", "leave", "obog") is True

	own = get_own_answer(2026, 2027, "100")
	assert (own["fiscal_year"], own["answer"], own["after_leaving"]) == (2026, "leave", "obog")
	assert save_own_answer(2026, 2027, "100", "leave", "withdraw") is True
	assert count_pending_leaves() == [{"fiscal_year": 2026, "count": 1}]

	save_own_answer(2026, 2027, "100", None, None)
	assert count_pending_leaves() == []
	own = get_own_answer(2026, 2027, "100")
	assert (own["fiscal_year"], own["answer"]) == (2027, None)


@pytest.mark.parametrize("answer", ["stay", "graduate", None])
def test_cancelling_leave_after_closing_restores_answer(year_end_db, answer):
	"""締め切り後の退学・転出を取り消すと、締め切りまでに出した回答と回答日時に戻る（#357）"""
	if answer:
		_query(year_end_db, f"UPDATE year_end_responses SET answer = '{answer}', answered_at = '2027-03-05T03:00:00Z'")
	before = _rows(year_end_db, ["year_end_responses"])

	save_own_answer(2026, 2026, "100", "leave", "obog")
	save_own_answer(2026, 2026, "100", "leave", "withdraw")
	assert get_own_answer(2026, 2026, "100")["answer"] == "leave"
	save_own_answer(2026, 2026, "100", None, None)

	assert _rows(year_end_db, ["year_end_responses"]) == before
