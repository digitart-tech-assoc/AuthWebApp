"""役割: アカウントを変えた人の情報を、今のアカウントにまとめる（#429）

「前のアカウント」の人（people の行）を残し、「今のアカウント」を本アカウントにする。前のアカウントは former にする。
今のアカウントに別の people の行があれば、その人の記録を残す人に移してから、行を消す。
確認（preview）と実行（merge）は同じ plan を使い、確認した後に内容が変わっていたら実行しない。

前のアカウントがサーバーを抜けていることと、今のアカウントがサーバーにいることは、呼び出し元が Discord で確認して presence で渡す。
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from app.core.config import SUB_ACCOUNT_LIMIT, MembershipType
from app.core.exceptions import PersonMergeError
from app.core.membership_roles import membership_role_ids
from app.db.audit_repository import (
	ACTION_DELETE,
	ACTION_UPDATE,
	SYSTEM_DB,
	TARGET_PAID_INVITATION,
	TARGET_PERSON,
	AuditContext,
	AuditLog,
	insert_audit_logs,
)
from app.db.connection import _connect, _log_db_access, retry_on_deadlock
from app.db.guild_repository import member_roles_audit_logs
from app.db.membership_assignment_repository import SAVE_MANAGED_TYPES, lock_memberships, membership_audit_logs
from app.db.membership_history import SOURCE_MERGE
from app.db.people_repository import ensure_and_lock_accounts, sync_people
from app.db.role_assignment_repository import mirror_assignments

_VOID_REASON = "アカウントの統合（同じ人の支払いが重複していたため）"
_JOINED_TYPES = frozenset({MembershipType.MEMBER, MembershipType.OBOG})
# 検索の結果の上限。超えたら、検索語を足してもらう
SEARCH_LIMIT = 10
# 人（person_id）で持つ記録。統合で消える人の行を、残す人に移す
_PERSON_TABLES = (
	"payments", "join_requests", "member_survey_responses", "email_verifications", "memberships", "student_profiles",
)


@dataclass(frozen=True)
class Presence:
	"""Discord で確認した、サーバーにいるかどうか"""

	old_in_guild: bool
	new_in_guild: bool


@dataclass
class _Account:
	discord_id: str
	person_id: Any = None
	account_type: str = "main"
	username: str | None = None
	display_name: str | None = None
	name: str | None = None
	student_number: str | None = None
	has_profile: bool = False
	# 会員種別（admin を除く） -> user_memberships の行が変わっていないかを確かめる値
	types: dict[str, str] = field(default_factory=dict)
	role_ids: set[str] = field(default_factory=set)
	sub_ids: list[str] = field(default_factory=list)

	def public(self) -> dict[str, Any]:
		return {
			"discord_id": self.discord_id,
			"username": self.username,
			"display_name": self.display_name,
			"name": self.name,
			"student_number": self.student_number,
			"membership_types": sorted(self.types),
		}


@dataclass
class _Plan:
	old: _Account
	new: _Account
	blockers: list[str] = field(default_factory=list)
	membership_type: str | None = None
	# 残す支払いと、取り消し済みにする支払い: (id, 記録の日時, 記録した人, メモ)
	kept_payment: tuple[Any, ...] | None = None
	voided_payment: tuple[Any, ...] | None = None
	moved: dict[str, int] = field(default_factory=dict)
	token: str = ""

	@property
	def removed_person_id(self) -> Any:
		"""統合で消える人。今のアカウントに人がいないときと、もともと同じ人のときは None"""
		return self.new.person_id if self.new.person_id != self.old.person_id else None


def _rows(cur: Any, sql: str, *params: Any) -> list[tuple[Any, ...]]:
	# 辞書を 1 つだけ渡したときは、名前付きの引数として使う
	cur.execute(sql, params[0] if len(params) == 1 and isinstance(params[0], dict) else params)
	return cur.fetchall()


def _fetch_account(cur: Any, discord_id: str) -> _Account:
	"""アカウントの今の内容。

	discord_accounts に行がない（参加の通知を受け取れず、同期もまだの）人の、ロールの割当なども読む。
	実行のときは先に行を作るため、確認のときに読まないと、内容が変わったと判断して統合できない。
	"""
	rows = _rows(
		cur,
		"""
		SELECT a.person_id, COALESCE(a.account_type, 'main'), a.username, a.display_name, COALESCE(p.name, j.name), p.student_number,
			p.id IS NOT NULL
		FROM (SELECT %s::text AS discord_id) t
		LEFT JOIN discord_accounts a ON a.discord_id = t.discord_id
		LEFT JOIN student_profiles p ON p.discord_id = t.discord_id
		LEFT JOIN LATERAL (
			SELECT name FROM join_requests WHERE person_id = a.person_id
			ORDER BY discord_linked_at DESC NULLS LAST, updated_at DESC, id LIMIT 1
		) j ON true
		""",
		discord_id,
	)
	account = _Account(discord_id, *rows[0])
	account.types = dict(_rows(
		cur,
		"""
		SELECT membership_type, concat_ws('/', assigned_by, assigned_at) FROM user_memberships
		WHERE discord_id = %s AND membership_type <> 'admin'
		""",
		discord_id,
	))
	account.role_ids = {
		row[0] for row in _rows(cur, "SELECT role_id FROM role_member_assignments WHERE user_id = %s", discord_id)
	}
	account.sub_ids = [
		row[0] for row in _rows(
			cur, "SELECT discord_id FROM user_memberships WHERE owner_discord_id = %s ORDER BY discord_id", discord_id,
		)
	]
	return account


def _build_plan(cur: Any, old_id: str, new_id: str, presence: Presence) -> _Plan:
	"""今の DB の内容から、統合で行うことと、中止する理由を求める。何も変更しない。"""
	plan = _Plan(_fetch_account(cur, old_id), _fetch_account(cur, new_id))
	old, new, block = plan.old, plan.new, plan.blockers.append
	if old.person_id is None:
		block("old_not_found")
	if presence.old_in_guild:
		block("old_in_server")
	if not presence.new_in_guild:
		block("new_not_in_server")
	if MembershipType.SUB_USER in {*old.types, *new.types} or "sub" in (old.account_type, new.account_type):
		block("sub_account")
	same_person = old.person_id is not None and old.person_id == new.person_id
	if old.account_type == "former" or (same_person and new.account_type == "main"):
		block("already_merged")
	elif new.account_type == "former" and not same_person:
		block("new_is_former")
	if old.has_profile and new.has_profile:
		block("both_have_profile")
	joined = [_JOINED_TYPES & set(account.types) for account in (old, new)]
	if joined[0] and joined[1] and joined[0] != joined[1]:
		block("membership_conflict")
	if len(old.sub_ids) + len(new.sub_ids) > SUB_ACCOUNT_LIMIT:
		block("sub_account_limit")

	held = {*old.types, *new.types}
	plan.membership_type = next(
		(t for t in (MembershipType.MEMBER, MembershipType.OBOG, MembershipType.PRE_MEMBER) if t in held), None,
	)
	if plan.membership_type is not None and not membership_role_ids()[plan.membership_type]:
		block("role_not_configured")

	person_ids = [person_id for person_id in {old.person_id, new.person_id} if person_id is not None]
	payments = _rows(
		cur,
		"""
		SELECT id, recorded_at, recorded_by, note, person_id FROM payments
		WHERE person_id = ANY(%s::uuid[]) AND voided_at IS NULL ORDER BY recorded_at, id
		""",
		person_ids,
	)
	plan.kept_payment = payments[0] if payments else None
	plan.voided_payment = payments[1] if len(payments) > 1 else None
	if _rows(
		cur,
		"""
		SELECT 1 FROM member_survey_responses WHERE person_id = ANY(%s::uuid[])
		GROUP BY survey_version HAVING count(*) > 1
		""",
		person_ids,
	):
		block("survey_overlap")
	if _rows(
		cur, "SELECT 1 FROM year_end_responses WHERE discord_id = ANY(%s) GROUP BY fiscal_year HAVING count(*) > 1", [old_id, new_id],
	):
		block("year_end_overlap")

	# 今のアカウントに新しく結び付く記録。前のアカウントの人の記録は、人の行を残すため、もとから結び付いている
	records = {
		"join_requests": _rows(cur, "SELECT id FROM join_requests WHERE person_id = ANY(%s::uuid[]) ORDER BY id", person_ids),
		"survey_responses": _rows(
			cur, "SELECT id FROM member_survey_responses WHERE person_id = ANY(%s::uuid[]) ORDER BY id", person_ids,
		),
		"year_end_responses": _rows(
			cur, "SELECT discord_id, fiscal_year FROM year_end_responses WHERE discord_id = ANY(%s) ORDER BY 1, 2", [old_id, new_id],
		),
	}
	plan.moved = {
		"profile": int(old.has_profile or new.has_profile),
		"payments": len(payments),
		"sub_accounts": len(old.sub_ids) + len(new.sub_ids),
		**{name: len(rows) for name, rows in records.items()},
	}
	state = [
		[
			(a.discord_id, a.person_id, a.account_type, a.has_profile, a.name, a.student_number, sorted(a.types.items()),
				sorted(a.role_ids), a.sub_ids)
			for a in (old, new)
		],
		payments, records, plan.blockers,
	]
	plan.token = hashlib.sha256(json.dumps(state, default=str, sort_keys=True).encode()).hexdigest()
	return plan


def _search_pattern(query: str) -> str:
	"""全角と半角・空白の有無を区別しない、部分一致のパターンにする。% などの記号は、文字として扱う。"""
	text = "".join(unicodedata.normalize("NFKC", query).split())
	for char in "\\%_":
		text = text.replace(char, f"\\{char}")
	return f"%{text}%"


def search_accounts(query: str) -> dict[str, Any]:
	"""学生番号・氏名・Discord 名・Discord ID から、アカウントを探す。サーバーを抜けた人も含む。

	学生番号と氏名は、プロフィールの値を優先し、氏名はなければ申請の値を使う。truncated は、上限を超えたか。
	"""
	# 検索語は個人情報を含むためログに出さない
	_log_db_access("search_accounts", {})
	with _connect() as conn:
		with conn.cursor() as cur:
			rows = _rows(
				cur,
				"""
				SELECT * FROM (
					SELECT a.discord_id, a.username, a.display_name, COALESCE(p.name, j.name) AS name, p.student_number,
						a.account_type, a.joined_at IS NOT NULL AND a.left_at IS NULL AS in_server,
						ARRAY(
							SELECT membership_type FROM user_memberships m
							WHERE m.discord_id = a.discord_id AND m.membership_type <> 'admin' ORDER BY 1
						) AS types
					FROM discord_accounts a
					LEFT JOIN student_profiles p ON p.discord_id = a.discord_id
					LEFT JOIN LATERAL (
						SELECT name FROM join_requests WHERE person_id = a.person_id AND a.account_type = 'main'
						ORDER BY discord_linked_at DESC NULLS LAST, updated_at DESC, id LIMIT 1
					) j ON true
				) s
				WHERE s.discord_id = %(exact)s OR s.student_number ILIKE %(pattern)s
					OR regexp_replace(s.name, '[[:space:]　]', '', 'g') ILIKE %(pattern)s
					OR regexp_replace(s.username, '[[:space:]　]', '', 'g') ILIKE %(pattern)s
					OR regexp_replace(s.display_name, '[[:space:]　]', '', 'g') ILIKE %(pattern)s
				ORDER BY s.discord_id
				LIMIT %(limit)s
				""",
				{"exact": query.strip(), "pattern": _search_pattern(query), "limit": SEARCH_LIMIT + 1},
			)
	keys = ("discord_id", "username", "display_name", "name", "student_number", "account_type", "in_server", "membership_types")
	return {"accounts": [dict(zip(keys, row)) for row in rows[:SEARCH_LIMIT]], "truncated": len(rows) > SEARCH_LIMIT}


def _payment_dict(payment: tuple[Any, ...] | None) -> dict[str, Any] | None:
	return None if payment is None else {"recorded_at": payment[1].isoformat(), "note": payment[3]}


def preview_merge(old_id: str, new_id: str, presence: Presence) -> dict[str, Any]:
	"""統合で行うことと、中止になる理由を返す。何も変更しない。"""
	_log_db_access("preview_merge", {})
	with _connect() as conn:
		with conn.cursor() as cur:
			plan = _build_plan(cur, old_id, new_id, presence)
	return {
		"old": plan.old.public(),
		"new": plan.new.public(),
		"membership_type": plan.membership_type,
		"records": plan.moved,
		"kept_payment": _payment_dict(plan.kept_payment),
		"voided_payment": _payment_dict(plan.voided_payment),
		"blockers": [{"code": code, "message": PersonMergeError.MESSAGES[code]} for code in plan.blockers],
		"plan_token": plan.token,
	}


@retry_on_deadlock
def merge_people(
	old_id: str, new_id: str, plan_token: str, verified_by: str, presence: Presence, audit: AuditContext,
	unmanageable_role_ids: frozenset[str] = frozenset(),
) -> dict[str, Any]:
	"""1 つのトランザクションで統合する。Discord のロールは変えない（割当だけを変え、次の push で反映する）。

	中止する理由があるときと、確認した内容（plan_token）から変わっているときは、何も変えずに PersonMergeError にする。
	"""
	_log_db_access("merge_people", {})
	with _connect() as conn:
		with conn.cursor() as cur:
			lock_memberships(cur)
			_lock(cur, old_id, new_id)
			plan = _build_plan(cur, old_id, new_id, presence)
			if plan.blockers:
				raise PersonMergeError(plan.blockers[0])
			if plan.token != plan_token:
				raise PersonMergeError("plan_changed")
			_void_duplicated_payment(cur, plan, audit)
			_end_duplicated_membership(cur, plan)
			_move_person(cur, plan)
			_move_account_records(cur, plan, audit)
			_move_roles(cur, plan, audit, unmanageable_role_ids)
			sync_people(cur, [old_id, new_id, *plan.old.sub_ids, *plan.new.sub_ids], source=SOURCE_MERGE)
			insert_audit_logs(cur, audit, [AuditLog(
				SYSTEM_DB, TARGET_PERSON, str(plan.old.person_id), ACTION_UPDATE,
				before={
					"discord_id": old_id,
					"merged_person_id": str(plan.removed_person_id) if plan.removed_person_id is not None else None,
				},
				after={
					"discord_id": new_id, "verified_by": verified_by, "records": plan.moved,
					"voided_payment_id": str(plan.voided_payment[0]) if plan.voided_payment else None,
				},
			)])
			conn.commit()
	return {"membership_type": plan.membership_type, "payment_voided": plan.voided_payment is not None}


def _lock(cur: Any, old_id: str, new_id: str) -> None:
	"""2 人のすべてのアカウントを Discord ID の順に、人を person_id の順にロックする。"""
	ids = [row[0] for row in _rows(
		cur,
		"""
		SELECT discord_id FROM discord_accounts
		WHERE person_id IN (SELECT person_id FROM discord_accounts WHERE discord_id = ANY(%s))
		""",
		[old_id, new_id],
	)]
	ensure_and_lock_accounts(cur, sorted({old_id, new_id, *ids}))
	cur.execute(
		"""
		SELECT 1 FROM people WHERE id IN (SELECT person_id FROM discord_accounts WHERE discord_id = ANY(%s))
		ORDER BY id FOR UPDATE
		""",
		([old_id, new_id],),
	)


def _void_duplicated_payment(cur: Any, plan: _Plan, audit: AuditContext) -> None:
	"""両方に取り消していない支払いがあれば、後に記録したほうを取り消し済みにする。画面での取り消しの条件は適用しない。"""
	if plan.voided_payment is None:
		return
	payment_id, recorded_at, recorded_by, note, person_id = plan.voided_payment
	cur.execute(
		"UPDATE payments SET voided_at = now(), voided_by = %s, void_reason = %s WHERE id = %s",
		(audit.actor_discord_id or audit.actor_sub, _VOID_REASON, payment_id),
	)
	payer = plan.old if person_id == plan.old.person_id else plan.new
	insert_audit_logs(cur, audit, [AuditLog(
		SYSTEM_DB, TARGET_PAID_INVITATION, payer.discord_id, ACTION_DELETE,
		before={
			"payment_id": str(payment_id), "note": note, "assigned_by": recorded_by, "assigned_at": recorded_at.isoformat(),
		},
		after={"reason": _VOID_REASON},
	)])


def _end_duplicated_membership(cur: Any, plan: _Plan) -> None:
	"""引き継がないほうの人の、今の会員種別の履歴を終える（終了していない行は 1 人 1 つのため）。"""
	if plan.removed_person_id is None:
		return
	from_old = plan.membership_type in plan.old.types
	cur.execute(
		"""
		UPDATE memberships SET ended_at = GREATEST(now(), started_at), end_reason = %s
		WHERE person_id = %s AND ended_at IS NULL
		""",
		(SOURCE_MERGE, plan.removed_person_id if from_old else plan.old.person_id),
	)


def _move_person(cur: Any, plan: _Plan) -> None:
	"""前のアカウントを former にし、今のアカウントと記録を残す人に移す。"""
	# Discord で退出を確認したため、次の「Discord から同期」を待たずに退出済みにする
	cur.execute("DELETE FROM guild_members WHERE user_id = %s", (plan.old.discord_id,))
	cur.execute(
		"""
		UPDATE discord_accounts SET account_type = 'former', updated_at = now(),
			left_at = COALESCE(left_at, CASE WHEN joined_at IS NOT NULL THEN now() END)
		WHERE discord_id = %s
		""",
		(plan.old.discord_id,),
	)
	if plan.removed_person_id is not None:
		for table in _PERSON_TABLES:
			cur.execute(
				f"UPDATE {table} SET person_id = %s WHERE person_id = %s", (plan.old.person_id, plan.removed_person_id),
			)
		cur.execute(
			"UPDATE discord_accounts SET person_id = %s, updated_at = now() WHERE person_id = %s",
			(plan.old.person_id, plan.removed_person_id),
		)
	cur.execute(
		"UPDATE discord_accounts SET person_id = %s, account_type = 'main', updated_at = now() WHERE discord_id = %s",
		(plan.old.person_id, plan.new.discord_id),
	)
	if plan.removed_person_id is not None:
		cur.execute("DELETE FROM people WHERE id = %s", (plan.removed_person_id,))


def _move_account_records(cur: Any, plan: _Plan, audit: AuditContext) -> None:
	"""Discord ID で持つ記録（プロフィール・年度末の回答・会員種別・サブアカウントの持ち主）を、今のアカウントに移す。"""
	old_id, new_id = plan.old.discord_id, plan.new.discord_id
	for table in ("student_profiles", "year_end_responses"):
		cur.execute(f"UPDATE {table} SET discord_id = %s WHERE discord_id = %s", (new_id, old_id))
	cur.execute("UPDATE user_memberships SET owner_discord_id = %s WHERE owner_discord_id = %s", (new_id, old_id))
	# 前のアカウントが発行した招待を、使えないままにしない
	cur.execute("DELETE FROM sub_account_invites WHERE issuer_discord_id = %s AND used_at IS NULL", (old_id,))

	winner = plan.old if plan.membership_type in plan.old.types else plan.new
	cur.execute(
		"""
		DELETE FROM user_memberships
		WHERE discord_id = ANY(%s) AND membership_type <> 'admin' AND NOT (discord_id = %s AND membership_type = %s)
		""",
		([old_id, new_id], winner.discord_id, plan.membership_type or ""),
	)
	cur.execute(
		"UPDATE user_memberships SET discord_id = %s WHERE discord_id = %s AND membership_type <> 'admin'", (new_id, old_id),
	)
	after = {plan.membership_type} if plan.membership_type is not None else set()
	insert_audit_logs(cur, audit, [
		*membership_audit_logs(old_id, [], sorted(plan.old.types)),
		*membership_audit_logs(new_id, sorted(after - set(plan.new.types)), sorted(set(plan.new.types) - after)),
	])


def _move_roles(cur: Any, plan: _Plan, audit: AuditContext, unmanageable_role_ids: frozenset[str]) -> None:
	"""ロールの割当を今のアカウントに移す。種別のロールは、引き継ぐ種別のものだけにする。

	admin のロールと、Bot が操作できないロールは移さない（Discord で直接付け外しするため）。
	"""
	configured = membership_role_ids()
	type_role_ids = {role_id for m_type in SAVE_MANAGED_TYPES for role_id in configured[m_type]}
	kept = {*configured[MembershipType.ADMIN], *unmanageable_role_ids} - type_role_ids
	old_role_ids = plan.old.role_ids - kept
	desired = (plan.new.role_ids | old_role_ids) - type_role_ids
	if plan.membership_type is not None:
		desired |= set(configured[plan.membership_type])
	for account, added, removed in (
		(plan.old, set(), old_role_ids),
		(plan.new, desired - plan.new.role_ids, plan.new.role_ids - desired),
	):
		cur.execute(
			"DELETE FROM role_member_assignments WHERE user_id = %s AND role_id = ANY(%s)", (account.discord_id, sorted(removed)),
		)
		cur.execute(
			"INSERT INTO role_member_assignments (role_id, user_id) SELECT r, %s FROM unnest(%s::text[]) AS r ON CONFLICT DO NOTHING",
			(account.discord_id, sorted(added)),
		)
		insert_audit_logs(cur, audit, member_roles_audit_logs(account.discord_id, sorted(added), sorted(removed)))
	mirror_assignments(cur, discord_ids=[plan.old.discord_id, plan.new.discord_id])
