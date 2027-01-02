"""ロール関連テーブル（role_categories / role_manifests / role_member_assignments / role_audit_logs / user_memberships）の
インメモリの代替。リポジトリ関数が発行する SQL だけを解釈する。
people / discord_accounts への書き込み（sync_people など。#364）は people_sql に控えるだけで、解釈しない（実 DB のテスト test_people.py で確認する）。
user_memberships の既存行の確認（register_pre_member の SELECT）は、未登録として扱う。
本会員化（upsert_student_profile_and_promote）のため、payments と student_profiles も最小限だけ扱う。
deadlock_on に SQL の先頭を入れると、その文を実行したとき deadlocks 回まで DeadlockDetected を送出する（#264）。

_connect() の代わりに使い、with を抜けるときに _PooledConnection と同じく、正常終了なら commit、例外なら rollback する。
"""

from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from typing import Any

from psycopg import errors as pg_errors

CATEGORY_COLUMNS = ("id", "name", "display_order", "is_collapsed", "permissions", "is_restricted")
ROLE_COLUMNS = ("role_id", "name", "color", "hoist", "mentionable", "permissions", "position", "category_id", "is_our_bot", "is_locked")
AUDIT_COLUMNS = (
	"request_id", "operation", "system", "target_type", "target_id", "action",
	"before", "after", "actor_sub", "actor_discord_id",
)


def is_people_sql(sql: str) -> bool:
	"""people / discord_accounts / role_assignments を合わせる SQL か（app/db/people_repository.py。#364・#369）。"""
	if "role_assignments" in sql:
		return True  # 新しい割当のテーブルに写す SQL（app/db/role_assignment_repository.py。#369）
	if any(s in sql for s in ("FROM payments", "FROM email_verifications")) or sql.startswith("SELECT person_id FROM discord_accounts"):
		return False  # 支払いの確認と、支払う人の取得（#365）、認証コードの確認（#367）
	return "discord_accounts" in sql or "SELECT owner_discord_id FROM user_memberships WHERE discord_id = ANY(%s)" in sql


class AuditInsertError(Exception):
	"""role_audit_logs への INSERT を失敗させるときに送出する例外。"""


class FakeRoleDB:
	def __init__(self):
		self.categories: dict[str, dict[str, Any]] = {}
		self.roles: dict[str, dict[str, Any]] = {}
		# role_push_baselines。role_id -> 基準値
		self.push_baselines: dict[str, dict[str, Any]] = {}
		self.assignments: set[tuple[str, str]] = set()
		# (discord_id, membership_type) -> assigned_by
		self.memberships: dict[tuple[str, str], str | None] = {}
		# サブアカウントの Discord ID -> 本アカウントの Discord ID（sub_user の行の owner_discord_id）
		self.owners: dict[str, str] = {}
		# sub_account_invites。token_hash -> 行
		self.invites: dict[str, dict[str, Any]] = {}
		self.paid_ids: set[str] = set()
		# discord_id -> profile_id
		self.student_profiles: dict[str, str] = {}
		# discord_id -> 最新の OTP の (verified, email_aoyama)
		self.email_verifications: dict[str, tuple[bool, str]] = {}
		self.audit_logs: list[dict[str, Any]] = []
		self.advisory_locks: list[str] = []
		self.executed: list[str] = []
		self.people_sql: list[tuple[str, tuple]] = []
		self.fail_audit_insert = False
		self.deadlock_on: str | None = None
		self.deadlocks = 0
		self.commits = 0
		self.rollbacks = 0

	# --- 初期データ ---
	def add_category(self, id: str, name: str = "cat", **kwargs: Any) -> None:
		row = {"id": id, "name": name, "display_order": 0, "is_collapsed": False, "permissions": 0, "is_restricted": False}
		row.update(kwargs)
		self.categories[id] = row

	def add_role(self, role_id: str, name: str = "role", **kwargs: Any) -> None:
		row = {
			"role_id": role_id, "name": name, "color": "#000000", "hoist": False, "mentionable": False,
			"permissions": 0, "position": 1, "category_id": None, "is_our_bot": False, "is_locked": False,
		}
		row.update(kwargs)
		self.roles[role_id] = row

	def assign(self, role_id: str, *user_ids: str) -> None:
		for user_id in user_ids:
			self.assignments.add((role_id, user_id))

	def add_membership(
		self, discord_id: str, membership_type: str, assigned_by: str | None = None, owner: str | None = None,
	) -> None:
		self.memberships[(discord_id, membership_type)] = assigned_by
		if owner is not None:
			self.owners[discord_id] = owner

	def membership_types_of(self, discord_id: str) -> set[str]:
		return {t for d, t in self.memberships if d == discord_id}

	def members_of(self, role_id: str) -> set[str]:
		return {u for r, u in self.assignments if r == role_id}

	def connect(self) -> "FakeConnection":
		return FakeConnection(self)

	def writes(self) -> list[str]:
		return [sql for sql in self.executed if not sql.startswith("SELECT")]

	def _state(self):
		return (
			copy.deepcopy(self.categories), copy.deepcopy(self.roles), set(self.assignments),
			dict(self.memberships), set(self.paid_ids), dict(self.student_profiles), list(self.audit_logs),
			dict(self.owners), copy.deepcopy(self.invites),
		)

	def _restore(self, state) -> None:
		(
			self.categories, self.roles, self.assignments, self.memberships, self.paid_ids,
			self.student_profiles, self.audit_logs, self.owners, self.invites,
		) = state


class FakeConnection:
	def __init__(self, db: FakeRoleDB):
		self.db = db
		self._saved = db._state()

	def __enter__(self):
		return self

	def __exit__(self, exc_type, exc, tb):
		if exc_type is None:
			self.commit()
		else:
			self.rollback()
		return False

	def cursor(self):
		return FakeCursor(self.db)

	def commit(self):
		self.db.commits += 1
		self._saved = self.db._state()

	def rollback(self):
		self.db.rollbacks += 1
		self.db._restore(self._saved)

	def close(self):
		pass


class FakeCursor:
	def __init__(self, db: FakeRoleDB):
		self.db = db
		self.rowcount = 0
		self._rows: list[tuple] = []

	def __enter__(self):
		return self

	def __exit__(self, *args):
		return False

	def fetchall(self):
		return list(self._rows)

	def fetchone(self):
		return self._rows[0] if self._rows else None

	def execute(self, sql: str, params: tuple | None = None) -> None:
		db = self.db
		q = " ".join(sql.split())
		params = params or ()
		self._rows = []
		self.rowcount = 0
		if is_people_sql(q):
			db.people_sql.append((q, params))
			return
		db.executed.append(q)
		if db.deadlocks > 0 and db.deadlock_on is not None and q.startswith(db.deadlock_on):
			db.deadlocks -= 1
			raise pg_errors.DeadlockDetected("deadlock detected")

		if q.startswith("SELECT user_id FROM role_member_assignments WHERE role_id = %s"):
			self._rows = [(u,) for u in sorted(db.members_of(params[0]))]
		elif q.startswith("SELECT role_id FROM role_member_assignments WHERE user_id = %s"):
			self._rows = [(r,) for r, u in sorted(db.assignments) if u == params[0]]
		elif q.startswith("SELECT role_id, user_id FROM role_member_assignments WHERE role_id = %s"):
			self._rows = [(r, u) for r, u in sorted(db.assignments) if r == params[0]]
		elif q.startswith("SELECT " + ", ".join(CATEGORY_COLUMNS) + " FROM role_categories"):
			self._rows = [tuple(row[c] for c in CATEGORY_COLUMNS) for row in self._filter(db.categories, "id", q, params)]
		elif q.startswith("SELECT " + ", ".join(ROLE_COLUMNS) + " FROM role_manifests"):
			self._rows = [tuple(row[c] for c in ROLE_COLUMNS) for row in self._filter(db.roles, "role_id", q, params)]
		elif q.startswith("DELETE FROM role_member_assignments WHERE role_id = %s AND user_id = %s"):
			key = (params[0], params[1])
			if key in db.assignments:
				db.assignments.discard(key)
				self.rowcount = 1
		elif q.startswith("INSERT INTO role_member_assignments"):
			key = (params[0], params[1])
			if key not in db.assignments:
				db.assignments.add(key)
				self.rowcount = 1
		elif q.startswith("DELETE FROM role_member_assignments WHERE role_id = ANY(%s) RETURNING role_id, user_id"):
			self._rows = [(r, u) for r, u in sorted(db.assignments) if r in params[0]]
			db.assignments -= set(self._rows)
			self.rowcount = len(self._rows)
		elif q.startswith("DELETE FROM role_manifests WHERE role_id = ANY(%s)"):
			targets = [rid for rid in db.roles if rid in params[0]]
			self._delete_roles(targets)
		elif q.startswith("DELETE FROM role_manifests WHERE role_id <> ALL(%s)"):
			targets = [rid for rid in db.roles if rid not in params[0]]
			self._delete_roles(targets)
			self._rows = [(rid,) for rid in targets]
		elif q.startswith("DELETE FROM role_categories WHERE id = ANY(%s)"):
			self._delete_categories([cid for cid in db.categories if cid in params[0]])
		elif q.startswith("DELETE FROM role_categories WHERE id <> ALL(%s)"):
			self._delete_categories([cid for cid in db.categories if cid not in params[0]])
		elif q.startswith("INSERT INTO role_categories"):
			row = dict(zip(CATEGORY_COLUMNS, params))
			db.categories[row["id"]] = row
			self.rowcount = 1
		elif q.startswith("INSERT INTO role_manifests"):
			row = dict(zip(ROLE_COLUMNS, params))
			# is_locked は INSERT に含まれない（既定値は FALSE。更新では変わらない）
			row["is_locked"] = db.roles.get(row["role_id"], {}).get("is_locked", False)
			if row["category_id"] is not None and row["category_id"] not in db.categories:
				raise AssertionError(f"foreign key violation: {row['category_id']}")
			db.roles[row["role_id"]] = row
			self.rowcount = 1
		elif q.startswith("UPDATE role_manifests SET role_id = %s WHERE role_id = %s"):
			new_id, old_id = params
			if old_id in db.roles:
				row = db.roles.pop(old_id)
				row["role_id"] = new_id
				db.roles[new_id] = row
				self.rowcount = 1
		elif q.startswith("DELETE FROM role_push_baselines"):
			db.push_baselines = {rid: r for rid, r in db.push_baselines.items() if rid in params[0]}
		elif q.startswith("INSERT INTO role_push_baselines"):
			db.push_baselines[params[0]] = dict(zip(("name", "color", "hoist", "mentionable", "permissions"), params[1:]))
		elif q.startswith("SELECT role_id, name, color, hoist, mentionable, permissions FROM role_push_baselines"):
			self._rows = [(rid, *r.values()) for rid, r in db.push_baselines.items()]
		elif q.startswith("UPDATE role_manifests SET is_locked = %s, position = %s"):
			is_locked, position, role_id = params
			db.roles[role_id].update(is_locked=is_locked, position=position)
			self.rowcount = 1
		elif q.startswith("UPDATE role_member_assignments SET role_id = %s WHERE role_id = %s"):
			new_id, old_id = params
			moved = {(r, u) for r, u in db.assignments if r == old_id}
			db.assignments -= moved
			db.assignments |= {(new_id, u) for _, u in moved}
			self.rowcount = len(moved)
		elif q.startswith("INSERT INTO role_audit_logs"):
			if db.fail_audit_insert:
				raise AuditInsertError("audit insert failed")
			row = dict(zip(AUDIT_COLUMNS, params))
			row["before"] = json.loads(row["before"]) if row["before"] is not None else None
			row["after"] = json.loads(row["after"]) if row["after"] is not None else None
			db.audit_logs.append(row)
			self.rowcount = 1
		elif q.startswith("SELECT 1 FROM role_audit_logs WHERE target_type = %s AND target_id = %s"):
			keys = ("target_type", "target_id", "request_id", "operation")
			self._rows = [(1,) for row in db.audit_logs if tuple(row[k] for k in keys) == tuple(params)][:1]
		elif q == "SELECT role_id FROM role_manifests WHERE role_id = ANY(%s)":
			self._rows = [(role_id,) for role_id in db.roles if role_id in params[0]]
		elif q == "SELECT discord_id FROM user_memberships WHERE membership_type = %s":
			self._rows = [(d,) for d, t in sorted(db.memberships) if t == params[0]]
		elif q.startswith("SELECT discord_id, membership_type, assigned_by, assigned_at, created_at FROM user_memberships"):
			self._rows = [(d, t, by, None, None) for (d, t), by in sorted(db.memberships.items()) if t == params[0]]
		elif q == "DELETE FROM user_memberships WHERE membership_type = %s AND discord_id = ANY(%s)":
			for discord_id in params[1]:
				db.memberships.pop((discord_id, params[0]), None)
		elif q == "SELECT count(*) FROM role_manifests":
			self._rows = [(len(db.roles),)]
		elif q.startswith("SELECT pg_advisory_xact_lock"):
			db.advisory_locks.append(params[0])
		elif q.startswith("SELECT membership_type FROM user_memberships WHERE discord_id = %s"):
			self._rows = [(t,) for d, t in sorted(db.memberships) if d == params[0]]
		elif q.startswith("SELECT assigned_at, created_at FROM user_memberships"):
			# register_pre_member: 未登録のメンバーとして扱う
			pass
		elif q == "SELECT role_id, user_id FROM role_member_assignments":
			self._rows = sorted(db.assignments)
		elif q == "SELECT discord_id, membership_type FROM user_memberships":
			self._rows = sorted(db.memberships)
		elif q.startswith("SELECT 1 FROM user_memberships WHERE discord_id = %s AND membership_type = 'member'"):
			self._rows = [(1,)] if (params[0], "member") in db.memberships else []
		elif q.startswith(("LOCK TABLE", "SET LOCAL lock_timeout")):
			pass
		elif q.startswith("SELECT 1 FROM user_memberships WHERE discord_id = %s AND membership_type = 'sub_user'"):
			self._rows = [(1,)] if (params[0], "sub_user") in db.memberships else []
		elif q.startswith("SELECT 1 FROM role_member_assignments WHERE user_id = %s AND role_id = ANY(%s)"):
			self._rows = [(1,)] if any((r, params[0]) in db.assignments for r in params[1]) else []
		elif q == "SELECT person_id FROM discord_accounts WHERE discord_id = %s":
			# 人の ID は、Discord ID と同じとみなす
			self._rows = [(params[0],)]
		elif q.startswith("INSERT INTO payments (person_id, note, recorded_by)"):
			self._rows = [] if params[0] in db.paid_ids else [(datetime.now(timezone.utc),)]
			db.paid_ids.add(params[0])
		elif q.startswith("DELETE FROM user_memberships WHERE discord_id = %s AND membership_type = 'pre_member'"):
			if (params[0], "pre_member") in db.memberships:
				assigned_by = db.memberships.pop((params[0], "pre_member"))
				self.rowcount = 1
				if "RETURNING assigned_by" in q:
					self._rows = [(assigned_by,)]
		elif q.startswith("SELECT 1 FROM user_memberships WHERE discord_id = %s AND membership_type = 'pre_member' FOR UPDATE"):
			self._rows = [(1,)] if (params[0], "pre_member") in db.memberships else []
		elif q.startswith("SELECT 1 FROM user_memberships WHERE discord_id = %s AND membership_type IN ('member', 'sub_user', 'obog')"):
			held = db.membership_types_of(params[0]) & {"member", "sub_user", "obog"}
			self._rows = [(1,)] if held else []
		elif q.startswith("SELECT 1 FROM payments p JOIN discord_accounts a"):
			self._rows = [(1,)] if params[0] in db.paid_ids else []
		elif q == "SELECT 1 FROM student_profiles WHERE discord_id = %s":
			self._rows = [(1,)] if params[0] in db.student_profiles else []
		elif q.startswith("SELECT verified_at IS NOT NULL, email FROM email_verifications WHERE person_id = ("):
			self._rows = [db.email_verifications[params[0]]] if params[0] in db.email_verifications else []
		elif q.startswith("SELECT id, student_number, grade, department FROM student_profiles WHERE discord_id = %s FOR UPDATE"):
			profile_id = db.student_profiles.get(params[0])
			self._rows = [(profile_id, "", None, "")] if profile_id is not None else []
		elif "FROM role_manifests r JOIN role_categories c ON c.id = r.category_id WHERE c.name = %s" in q:
			category_ids = {c["id"] for c in db.categories.values() if c["name"] == params[0]}
			self._rows = [(r["role_id"], r["name"]) for r in db.roles.values() if r["category_id"] in category_ids]
		elif q.startswith("INSERT INTO student_profiles"):
			db.student_profiles[params[1]] = params[0]
			self.rowcount = 1
		elif q.startswith("UPDATE student_profiles"):
			self.rowcount = 1 if params[-1] in db.student_profiles else 0
		elif q.startswith("INSERT INTO user_memberships (discord_id, membership_type, assigned_by, owner_discord_id"):
			db.memberships[(params[0], "sub_user")] = params[1]
			db.owners[params[0]] = params[2]
			self.rowcount = 1
		elif q.startswith("INSERT INTO user_memberships"):
			literal = next((t for t in ("pre_member", "member") if f"VALUES (%s, '{t}', %s," in q), None)
			if literal is not None:
				key, assigned_by = (params[0], literal), params[1]
			else:
				key, assigned_by = (params[0], params[1]), params[2] if len(params) > 2 else None
			if key not in db.memberships:
				db.memberships[key] = assigned_by
				self.rowcount = 1
				now = datetime(2026, 1, 1, tzinfo=timezone.utc)
				self._rows = [(now, now)]
		elif q.startswith("DELETE FROM user_memberships WHERE discord_id = %s AND membership_type = %s"):
			key = (params[0], params[1])
			if key in db.memberships:
				del db.memberships[key]
				self.rowcount = 1
				owner = db.owners.pop(params[0], None) if params[1] == "sub_user" else None
				if "RETURNING owner_discord_id" in q:
					self._rows = [(owner,)]
		elif q.startswith("DELETE FROM sub_account_invites WHERE issuer_discord_id = %s AND used_at IS NULL"):
			db.invites = {
				h: r for h, r in db.invites.items() if r["issuer_discord_id"] != params[0] or r["used_at"] is not None
			}
		elif q.startswith("SELECT issuer_discord_id, expires_at, used_at, used_by_discord_id FROM sub_account_invites"):
			row = db.invites.get(params[0])
			self._rows = [tuple(row[c] for c in ("issuer_discord_id", "expires_at", "used_at", "used_by_discord_id"))] if row else []
		elif q.startswith("UPDATE sub_account_invites SET used_at = now()"):
			db.invites[params[1]].update(used_at=datetime.now(timezone.utc), used_by_discord_id=params[0])
			self.rowcount = 1
		elif q.startswith("SELECT username, display_name, avatar FROM guild_members"):
			pass
		elif q.startswith("INSERT INTO sub_account_invites"):
			db.invites[params[0]] = {
				"issuer_discord_id": params[1], "expires_at": params[2], "used_at": None, "used_by_discord_id": None,
			}
		elif q.startswith("SELECT discord_id FROM user_memberships WHERE owner_discord_id = %s"):
			self._rows = [(d,) for d, owner in sorted(db.owners.items()) if owner == params[0]]
		else:
			raise AssertionError(f"unexpected SQL: {q}")

	def _filter(self, table: dict[str, dict[str, Any]], key: str, q: str, params: tuple) -> list[dict[str, Any]]:
		"""WHERE <key> = ANY(%s) [OR category_id = ANY(%s)] / WHERE なし（全件）に対応する。"""
		rows = [dict(row) for _, row in sorted(table.items())]
		if "WHERE" not in q:
			return rows
		ids = set(params[0])
		extra = set(params[1]) if "OR category_id = ANY(%s)" in q else set()
		return [row for row in rows if row[key] in ids or (extra and row.get("category_id") in extra)]

	def _delete_roles(self, targets: list[str]) -> None:
		for rid in targets:
			del self.db.roles[rid]
		self.rowcount = len(targets)

	def _delete_categories(self, targets: list[str]) -> None:
		for cid in targets:
			del self.db.categories[cid]
			# role_manifests.category_id は ON DELETE SET NULL
			for row in self.db.roles.values():
				if row["category_id"] == cid:
					row["category_id"] = None
		self.rowcount = len(targets)
