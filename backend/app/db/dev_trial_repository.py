"""役割: 開発環境専用 — 自分のアカウントで本入会を試す間の、記録の保存と書き戻し（#471）

始めるときに、本人の行をすべて dev_trial_snapshots に保存してから仮会員の状態にする（同じトランザクション）。
終わるときは、保存した行に書き戻し、保存したときと一致することを確かめてから確定する。一致しなければ何も変えない。
本人以外（サブアカウントなど）の行には触れない。
"""

from __future__ import annotations

import json
from typing import Any, NamedTuple

from app.core.config import MembershipType
from app.core.membership_roles import membership_role_ids
from app.db.connection import _connect
from app.db.membership_assignment_repository import fetch_sub_account_ids, lock_memberships
from app.db.people_repository import sync_people
from app.db.payment_repository import insert_payment
from app.db.profile_role_repository import fetch_department_roles, fetch_grade_roles

TRIAL_MARK = "dev-trial"
SOURCE_DEV = "dev"  # memberships の source と end_reason。試し終わると消える

# (テーブル, 主キー, 本人の行の条件)。参照される側から順に並べる。%(id)s は Discord ID、%(people)s は本人の人の ID
_TABLES: tuple[tuple[str, tuple[str, ...], str], ...] = (
	("people", ("id",), "t.id = ANY(%(people)s::uuid[])"),
	("discord_accounts", ("discord_id",), "t.discord_id = %(id)s"),
	("user_memberships", ("discord_id", "membership_type"), "t.discord_id = %(id)s"),
	("memberships", ("id",), "t.person_id = ANY(%(people)s::uuid[])"),
	("payments", ("id",), "t.person_id = ANY(%(people)s::uuid[])"),
	("join_requests", ("id",), "t.person_id = ANY(%(people)s::uuid[]) OR t.discord_id = %(id)s"),
	("student_profiles", ("id",), "t.person_id = ANY(%(people)s::uuid[]) OR t.discord_id = %(id)s"),
	("member_survey_responses", ("id",), "t.person_id = ANY(%(people)s::uuid[])"),
	("email_verifications", ("id",), "t.person_id = ANY(%(people)s::uuid[])"),
	("year_end_responses", ("fiscal_year", "discord_id"), "t.discord_id = %(id)s"),
	("role_member_assignments", ("role_id", "user_id"), "t.user_id = %(id)s"),
	("role_assignments", ("role_id", "discord_id"), "t.discord_id = %(id)s"),
)
_ROLE_TABLES = ("role_member_assignments", "role_assignments")


class DevTrialError(Exception):
	"""試し始める・元に戻すことができない。画面の文言は code から決める（frontend の trialMessages.ts）"""

	def __init__(self, code: str, message: str) -> None:
		super().__init__(message)
		self.code = code


class Snapshot(NamedTuple):
	guild_id: str
	discord_role_ids: list[str]


def _table_exists(cur: Any) -> bool:
	cur.execute("SELECT to_regclass('public.dev_trial_snapshots') IS NOT NULL")
	return cur.fetchone()[0]


def get_snapshot(discord_id: str) -> Snapshot | None:
	"""試している間なら、始めたときのサーバーと Discord のロールを返す。"""
	with _connect() as conn, conn.cursor() as cur:
		if not _table_exists(cur):
			return None
		cur.execute("SELECT guild_id, discord_role_ids FROM dev_trial_snapshots WHERE discord_id = %s", (discord_id,))
		row = cur.fetchone()
		return Snapshot(*row) if row else None


def _person_ids(cur: Any, discord_id: str) -> list[str]:
	cur.execute("SELECT person_id::text FROM discord_accounts WHERE discord_id = %s AND person_id IS NOT NULL", (discord_id,))
	return [row[0] for row in cur.fetchall()]


def _read(cur: Any, discord_id: str, people: list[str]) -> dict[str, list[dict]]:
	records: dict[str, list[dict]] = {}
	for table, keys, condition in _TABLES:
		order = ", ".join(f"t.{key}" for key in keys)
		cur.execute(
			f"SELECT to_jsonb(t) FROM {table} t WHERE {condition} ORDER BY {order} FOR UPDATE",
			{"id": discord_id, "people": people},
		)
		records[table] = [row[0] for row in cur.fetchall()]
	return records


def managed_role_ids(cur: Any, unmanageable: frozenset[str]) -> set[str]:
	"""本入会の前後で変わるロール（会員種別・学部学科・学年）のうち、Bot が操作できるもの"""
	role_ids = {role_id for ids in membership_role_ids().values() for role_id in ids}
	for resolved in (fetch_department_roles(cur, unmanageable), fetch_grade_roles(cur, unmanageable)):
		role_ids |= set(resolved.role_ids.values())
	return role_ids - unmanageable


def start_trial(
	discord_id: str, is_paid: bool, guild_id: str, discord_role_ids: list[str], unmanageable: frozenset[str],
) -> list[str]:
	"""本人の記録を保存し、本入会の前の仮会員にする。Discord で持つべきロールの ID を返す。"""
	with _connect() as conn, conn.cursor() as cur:
		if not _table_exists(cur):
			raise DevTrialError("not_migrated", "接続先の DB にマイグレーション 0027_dev_trial_snapshots が適用されていません")
		lock_memberships(cur)
		cur.execute("SELECT 1 FROM dev_trial_snapshots WHERE discord_id = %s", (discord_id,))
		if cur.fetchone():
			raise DevTrialError("already_started", "すでに試しています。元に戻してから始めてください")
		cur.execute("SELECT account_type FROM discord_accounts WHERE discord_id = %s FOR UPDATE", (discord_id,))
		row = cur.fetchone()
		cur.execute(
			"SELECT 1 FROM user_memberships WHERE discord_id = %s AND membership_type = 'sub_user'", (discord_id,),
		)
		# 人の記録を持ち主と共有しているため、書き戻すと持ち主の変更まで戻してしまう
		if cur.fetchone() or (row and row[0] != "main"):
			raise DevTrialError("sub_account", "サブアカウントと、使わなくなったアカウントでは試せません")

		# 本人が仮会員になると、サブアカウントの権限とロールも外れうるが、本人以外は戻せない
		if fetch_sub_account_ids(cur, discord_id):
			raise DevTrialError("has_sub_accounts", "サブアカウントを持つアカウントでは試せません")

		people = _person_ids(cur, discord_id)
		records = _read(cur, discord_id, people)
		cur.execute(
			"INSERT INTO dev_trial_snapshots (discord_id, guild_id, discord_role_ids, records) VALUES (%s, %s, %s, %s::jsonb)",
			(discord_id, guild_id, discord_role_ids, json.dumps(records)),
		)

		pre_member_roles = membership_role_ids()[MembershipType.PRE_MEMBER]
		removed = managed_role_ids(cur, unmanageable) - set(pre_member_roles)
		cur.execute("DELETE FROM student_profiles WHERE discord_id = %s", (discord_id,))
		cur.execute("DELETE FROM email_verifications WHERE person_id = ANY(%s::uuid[])", (people,))
		cur.execute("DELETE FROM user_memberships WHERE discord_id = %s", (discord_id,))
		cur.execute(
			"""
			INSERT INTO user_memberships (discord_id, membership_type, assigned_by, assigned_at, created_at)
			VALUES (%s, 'pre_member', %s, now(), now())
			""",
			(discord_id, TRIAL_MARK),
		)
		cur.execute(
			"DELETE FROM role_member_assignments WHERE user_id = %s AND role_id = ANY(%s)", (discord_id, sorted(removed)),
		)
		cur.execute("DELETE FROM role_assignments WHERE discord_id = %s AND role_id = ANY(%s)", (discord_id, sorted(removed)))
		for role_id in pre_member_roles:
			cur.execute(
				"INSERT INTO role_member_assignments (role_id, user_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
				(role_id, discord_id),
			)
		sync_people(cur, [discord_id], source=SOURCE_DEV)
		if is_paid:
			insert_payment(cur, discord_id, TRIAL_MARK, TRIAL_MARK, None)
		else:
			cur.execute(
				"""
				UPDATE payments SET voided_at = now(), voided_by = %s, void_reason = %s
				WHERE voided_at IS NULL AND person_id = ANY(%s::uuid[])
				""",
				(TRIAL_MARK, TRIAL_MARK, people),
			)
		conn.commit()
		return sorted((set(discord_role_ids) - removed) | (set(pre_member_roles) - unmanageable))


def finish_trial(discord_id: str) -> None:
	"""保存した記録に書き戻し、保存を消す。"""
	with _connect() as conn, conn.cursor() as cur:
		lock_memberships(cur)
		cur.execute("SELECT records FROM dev_trial_snapshots WHERE discord_id = %s FOR UPDATE", (discord_id,))
		row = cur.fetchone()
		if row is None:
			raise DevTrialError("not_started", "試していません")
		records: dict[str, list[dict]] = row[0]
		cur.execute("SELECT 1 FROM discord_accounts WHERE discord_id = %s FOR UPDATE", (discord_id,))

		# 試している間に消されたロールの割当は、戻せないため除く
		cur.execute("SELECT role_id FROM role_manifests")
		role_ids = {r[0] for r in cur.fetchall()}
		for table in _ROLE_TABLES:
			records[table] = [r for r in records[table] if r["role_id"] in role_ids]

		original = [person["id"] for person in records["people"]]
		params = {"id": discord_id, "people": sorted({*original, *_person_ids(cur, discord_id)})}

		# 大学メールの一致などで結び付いた、本人のものでなかった行は、消さずに結び付けだけを外す
		for table, own in (("join_requests", "t.discord_id IS NOT DISTINCT FROM %(id)s"), ("member_survey_responses", "false")):
			cur.execute(
				f"""
				UPDATE {table} t SET person_id = NULL
				WHERE t.person_id = ANY(%(people)s::uuid[]) AND NOT ({own}) AND t.id::text <> ALL(%(saved)s)
				""",
				{**params, "saved": [str(r["id"]) for r in records[table]]},
			)

		# 保存になかった行を、参照する側から消す（people は、ほかから参照されなくなった後に消す）
		for table, keys, condition in reversed(_TABLES):
			if table in ("people", "discord_accounts"):
				continue
			match = " AND ".join(f"s.{key} = t.{key}" for key in keys)
			cur.execute(
				f"""
				DELETE FROM {table} t WHERE ({condition})
				AND NOT EXISTS (SELECT 1 FROM jsonb_populate_recordset(NULL::{table}, %(rows)s::jsonb) s WHERE {match})
				""",
				{**params, "rows": json.dumps(records[table])},
			)
		for table, keys, _ in _TABLES:
			_upsert(cur, table, keys, records[table])
		if not records["discord_accounts"]:
			cur.execute("DELETE FROM discord_accounts WHERE discord_id = %s", (discord_id,))
		cur.execute(
			"""
			DELETE FROM people p WHERE p.id = ANY(%s::uuid[]) AND p.id <> ALL(%s::uuid[])
				AND NOT EXISTS (SELECT 1 FROM discord_accounts a WHERE a.person_id = p.id)
			""",
			(params["people"], original),
		)

		if not _matches(records, _read(cur, discord_id, params["people"])):
			raise DevTrialError("restore_mismatch", "保存した記録と一致しなかったため、何も変えずに中止しました")
		cur.execute("DELETE FROM dev_trial_snapshots WHERE discord_id = %s", (discord_id,))
		conn.commit()


def _matches(saved: dict[str, list[dict]], current: dict[str, list[dict]]) -> bool:
	"""書き戻した行が保存と同じか。保存した後に増えた列は、保存に値がないため比べない。"""
	return all(
		len(rows) == len(current[table])
		and all(row == {key: now[key] for key in row if key in now} for row, now in zip(rows, current[table]))
		for table, rows in saved.items()
	)


def _upsert(cur: Any, table: str, keys: tuple[str, ...], rows: list[dict]) -> None:
	if not rows:
		return
	# 保存した後に列が増えていても既定値になるよう、保存にある列だけを書く
	columns = list(rows[0])
	updates = ", ".join(f'"{c}" = EXCLUDED."{c}"' for c in columns if c not in keys)
	names = ", ".join(f'"{c}"' for c in columns)
	cur.execute(
		f"""
		INSERT INTO {table} ({names}) OVERRIDING SYSTEM VALUE
		SELECT {names} FROM jsonb_populate_recordset(NULL::{table}, %s::jsonb)
		ON CONFLICT ({", ".join(keys)}) DO {f"UPDATE SET {updates}" if updates else "NOTHING"}
		""",
		(json.dumps(rows),),
	)
