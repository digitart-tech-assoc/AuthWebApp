"""役割: 退会・失効した人の情報を、プライバシーポリシーの期限に合わせて DB から消す（#428）

app.scripts.purge_withdrawn から呼ぶ。どの関数も呼び出し元のトランザクションで動き、確定はしない。
会員種別が残っている人は消さない。サーバーにいる人は、名前と Discord ID を次の「Discord から同期」で書き直すため、登録情報だけを消す。
role_audit_logs は消さない（保存期間は 1 年で、退会とは別に数える）。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.core.grade import academic_year

# 退会・失効を取り消せる期間。ポリシーの期限（30 日）より短くする
GRACE_DAYS = 14
# Discord ID と支払いの記録の結び付きを残す期間。退会した年度の 4 年後の年度末まで
RETENTION_YEARS = 4
# 開発・本番の paid_invitations.assigned_by は NOT NULL のため、NULL の代わりに入れる
_DELETED = "deleted"

STATUS_PURGED = "purged"
STATUS_SKIPPED = "skipped"  # 確認した後に、対象から外れた
STATUS_HAS_MEMBERSHIP = "has_membership"
STATUS_IN_SERVER = "in_server"

_IN_SERVER = """(
	EXISTS (SELECT 1 FROM guild_members g WHERE g.user_id = a.discord_id)
	OR (a.joined_at IS NOT NULL AND a.left_at IS NULL)
)"""
_HAS_MEMBERSHIP = "EXISTS (SELECT 1 FROM user_memberships m WHERE m.discord_id = a.discord_id)"


@dataclass
class PurgeResult:
	"""1 人分の結果。counts は、テーブルごとの消した（値を空にした）行の数。"""

	status: str
	counts: Counter[str] = field(default_factory=Counter)
	discord_ids: list[str] = field(default_factory=list)
	in_server_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PurgeTargets:
	person_ids: list[Any]
	account_ids: list[str]  # どの人にも結び付いていないアカウント
	waiting: int  # 退会・失効から GRACE_DAYS 日たっていない人の数


def is_retention_over(withdrawn_at: datetime, now: datetime | None = None) -> bool:
	"""退会・失効した年度の 4 年後の年度末（日本時間の 3 月 31 日）を過ぎたか。"""
	return academic_year(now) > academic_year(withdrawn_at) + RETENTION_YEARS


def fetch_purge_targets(cur: Any) -> PurgeTargets:
	"""消す期限になった人とアカウントを返す。消すときに条件をもう一度確認する。"""
	cur.execute(
		"""
		SELECT p.id, p.withdrawn_at <= now() - make_interval(days => %s) FROM people p
		WHERE p.withdrawn_at IS NOT NULL AND EXISTS (SELECT 1 FROM discord_accounts a WHERE a.person_id = p.id)
		ORDER BY p.withdrawn_at, p.id
		""",
		(GRACE_DAYS,),
	)
	people = cur.fetchall()
	cur.execute(
		f"""
		SELECT a.discord_id FROM discord_accounts a
		WHERE a.person_id IS NULL AND a.left_at <= now() - make_interval(days => %s)
			AND NOT {_IN_SERVER} AND NOT {_HAS_MEMBERSHIP}
		ORDER BY a.discord_id
		""",
		(GRACE_DAYS,),
	)
	return PurgeTargets(
		[row[0] for row in people if row[1]], [row[0] for row in cur.fetchall()], sum(not row[1] for row in people),
	)


def _lock_accounts(cur: Any, condition: str, value: Any) -> list[tuple[str, bool, bool]]:
	"""アカウントを ID の順にロックし、(Discord ID, 会員種別があるか, サーバーにいるか) を返す。"""
	cur.execute(f"SELECT 1 FROM discord_accounts a WHERE {condition} ORDER BY a.discord_id FOR UPDATE", (value,))
	cur.execute(
		f"SELECT a.discord_id, {_HAS_MEMBERSHIP}, {_IN_SERVER} FROM discord_accounts a WHERE {condition} ORDER BY a.discord_id",
		(value,),
	)
	return cur.fetchall()


def purge_person(cur: Any, person_id: Any, now: datetime | None = None) -> PurgeResult:
	"""期限になった人の情報を消す。保存期限も過ぎていれば、Discord ID も消す。lock_memberships の後に呼ぶ。"""
	accounts = _lock_accounts(cur, "a.person_id = %s", person_id)
	cur.execute(
		"""
		SELECT withdrawn_at FROM people
		WHERE id = %s AND withdrawn_at <= now() - make_interval(days => %s) FOR UPDATE
		""",
		(person_id, GRACE_DAYS),
	)
	row = cur.fetchone()
	if row is None or not accounts:
		return PurgeResult(STATUS_SKIPPED)
	ids = [account[0] for account in accounts]
	if any(account[1] for account in accounts):
		return PurgeResult(STATUS_HAS_MEMBERSHIP, discord_ids=ids)
	result = PurgeResult(STATUS_PURGED, discord_ids=ids, in_server_ids=[account[0] for account in accounts if account[2]])
	_purge_registration(cur, ids, row[0], result.counts)
	left_ids = [account[0] for account in accounts if not account[2]]
	_purge_names(cur, left_ids, result.counts)
	# 出し直した申請が残っている間は、結び付く先のアカウントも残す
	cur.execute("SELECT 1 FROM join_requests WHERE discord_id = ANY(%s) LIMIT 1", (ids,))
	if cur.fetchone() is None and is_retention_over(row[0], now):
		_purge_discord_ids(cur, left_ids, result.counts)
	return result


def purge_account(cur: Any, discord_id: str) -> PurgeResult:
	"""どの人にも結び付いていない、サーバーを抜けたアカウント（外れたサブアカウントなど）を消す。"""
	accounts = _lock_accounts(
		cur, f"a.person_id IS NULL AND a.left_at <= now() - interval '{GRACE_DAYS} days' AND a.discord_id = %s", discord_id,
	)
	if not accounts or accounts[0][1] or accounts[0][2]:
		return PurgeResult(STATUS_SKIPPED)
	return _purge_all(cur, [discord_id])


def purge_by_request(cur: Any, discord_id: str) -> PurgeResult:
	"""本人からの申し出で、期限を待たずに、その人のすべてのアカウントの情報を Discord ID まで消す。

	会員種別が残っている人と、サーバーにいる人は消さない（先に退会の手続きをする）。
	"""
	cur.execute("SELECT person_id FROM discord_accounts WHERE discord_id = %s", (discord_id,))
	row = cur.fetchone()
	if row is not None and row[0] is not None:
		accounts = _lock_accounts(cur, "a.person_id = %s", row[0])
	else:
		accounts = _lock_accounts(cur, "a.discord_id = %s", discord_id)
	ids = [account[0] for account in accounts]
	if row is not None and discord_id not in ids:
		return PurgeResult(STATUS_SKIPPED)
	if any(account[1] for account in accounts):
		return PurgeResult(STATUS_HAS_MEMBERSHIP, discord_ids=ids)
	in_server_ids = [account[0] for account in accounts if account[2]]
	if in_server_ids:
		return PurgeResult(STATUS_IN_SERVER, discord_ids=ids, in_server_ids=in_server_ids)
	return _purge_all(cur, ids or [discord_id])


def _purge_all(cur: Any, ids: list[str]) -> PurgeResult:
	result = PurgeResult(STATUS_PURGED, discord_ids=ids)
	_purge_registration(cur, ids, None, result.counts)
	_purge_names(cur, ids, result.counts)
	_purge_discord_ids(cur, ids, result.counts)
	return result


def _run(cur: Any, counts: Counter[str], name: str, sql: str, params: tuple[Any, ...]) -> None:
	cur.execute(sql, params)
	if cur.rowcount > 0:
		counts[name] += cur.rowcount


def _purge_registration(cur: Any, ids: list[str], withdrawn_at: datetime | None, counts: Counter[str]) -> None:
	"""登録情報・申請・アンケート・会員種別の履歴・ログイン情報を消し、支払いの記録からメモと理由を消す。

	申請とアンケートは、人（person_id。#366）のほか、プロフィールのメール・学生番号でも探すため、プロフィールを最後に消す。
	確認していないメール・学生番号は、ほかの人のものかもしれないため使わない。
	withdrawn_at があれば、その後に出し直した申請は残す。
	"""
	cur.execute("SELECT DISTINCT person_id FROM discord_accounts WHERE discord_id = ANY(%s) AND person_id IS NOT NULL", (ids,))
	person_ids = [row[0] for row in cur.fetchall()]
	_run(
		cur, counts, "join_requests",
		"""
		WITH emails AS (
			SELECT lower(email_aoyama) AS email FROM student_profiles WHERE discord_id = ANY(%s) AND email_verified
			UNION SELECT lower(email_aoyama) FROM otp_records WHERE discord_id = ANY(%s) AND verified
			UNION SELECT lower(email) FROM email_verifications WHERE person_id = ANY(%s::uuid[]) AND verified_at IS NOT NULL
		)
		DELETE FROM join_requests j
		WHERE (j.discord_id = ANY(%s) OR j.person_id = ANY(%s::uuid[]) OR (
			j.person_id IS NULL AND j.discord_id IS NULL AND lower(j.email) IN (SELECT email FROM emails WHERE email <> '')
			AND NOT EXISTS (
				SELECT 1 FROM student_profiles o WHERE lower(o.email_aoyama) = lower(j.email) AND o.discord_id <> ALL(%s)
			)
		)) AND (%s::timestamptz IS NULL OR j.updated_at <= %s::timestamptz)
		""",
		(ids, ids, person_ids, ids, person_ids, ids, withdrawn_at, withdrawn_at),
	)
	_run(
		cur, counts, "member_survey_responses",
		"""
		DELETE FROM member_survey_responses s USING student_profiles p
		WHERE p.discord_id = ANY(%s) AND (s.profile_id = p.id OR (
			s.profile_id IS NULL AND s.student_number <> '' AND s.student_number = p.student_number AND p.email_verified
			AND NOT EXISTS (
				SELECT 1 FROM student_profiles o WHERE o.student_number = s.student_number AND o.discord_id <> ALL(%s)
			)
		))
		""",
		(ids, ids),
	)
	_run(
		cur, counts, "member_survey_responses",
		"DELETE FROM member_survey_responses WHERE person_id = ANY(%s::uuid[])", (person_ids,),
	)
	for table in ("memberships", "email_verifications"):
		_run(cur, counts, table, f"DELETE FROM {table} WHERE person_id = ANY(%s::uuid[])", (person_ids,))
	for table in ("student_profiles", "otp_records", "year_end_responses", "pre_member_removal_log", "dev_trial_snapshots"):
		_run(cur, counts, table, f"DELETE FROM {table} WHERE discord_id = ANY(%s)", (ids,))
	_run(
		cur, counts, "sub_account_invites",
		"DELETE FROM sub_account_invites WHERE issuer_discord_id = ANY(%s) OR used_by_discord_id = ANY(%s)", (ids, ids),
	)
	# サブアカウントだった人の支払いは持ち主のものなので、人のいないアカウントでは payments に触れない
	_run(
		cur, counts, "payments_text",
		"""
		UPDATE payments SET note = NULL, void_reason = NULL
		WHERE person_id IN (SELECT person_id FROM discord_accounts WHERE discord_id = ANY(%s))
			AND (note IS NOT NULL OR void_reason IS NOT NULL)
		""",
		(ids,),
	)
	_run(
		cur, counts, "paid_invitations_text",
		"""
		UPDATE paid_invitations SET note = NULL, user_id = NULL
		WHERE discord_id = ANY(%s) AND (note IS NOT NULL OR user_id IS NOT NULL)
		""",
		(ids,),
	)
	_purge_login(cur, ids, counts)


def _purge_login(cur: Any, ids: list[str], counts: Counter[str]) -> None:
	"""ログイン用のアカウントを消す。auth.users を消すと、セッションと Discord の情報も一緒に消える。"""
	# Supabase 以外の PostgreSQL（ローカル・CI）には auth スキーマがない
	cur.execute("SELECT to_regclass('auth.users') IS NOT NULL")
	if cur.fetchone()[0]:
		_run(
			cur, counts, "auth_users",
			"""
			DELETE FROM auth.users u
			WHERE u.id::text IN (SELECT user_id FROM users WHERE discord_id = ANY(%s))
				OR u.id IN (SELECT user_id FROM auth.identities WHERE provider = 'discord' AND provider_id = ANY(%s))
			""",
			(ids, ids),
		)
	_run(cur, counts, "users", "DELETE FROM users WHERE discord_id = ANY(%s)", (ids,))


def _purge_names(cur: Any, ids: list[str], counts: Counter[str]) -> None:
	_run(
		cur, counts, "discord_names",
		"""
		UPDATE discord_accounts SET username = NULL, display_name = NULL, avatar = NULL, updated_at = now()
		WHERE discord_id = ANY(%s) AND (username, display_name, avatar) IS DISTINCT FROM (NULL, NULL, NULL)
		""",
		(ids,),
	)
	_run(
		cur, counts, "role_member_assignments", "DELETE FROM role_member_assignments WHERE user_id = ANY(%s)", (ids,),
	)
	_run(cur, counts, "role_assignments", "DELETE FROM role_assignments WHERE discord_id = ANY(%s)", (ids,))


def _purge_discord_ids(cur: Any, ids: list[str], counts: Counter[str]) -> None:
	"""Discord ID を消す。支払いの記録（payments）は、どのアカウントとも結び付かない形で残る。"""
	_run(cur, counts, "paid_invitations", "DELETE FROM paid_invitations WHERE discord_id = ANY(%s)", (ids,))
	_run(cur, counts, "discord_accounts", "DELETE FROM discord_accounts WHERE discord_id = ANY(%s)", (ids,))
	# 管理者として、ほかの人の記録に残した ID
	for table, column in (
		("payments", "recorded_by"), ("payments", "voided_by"),
		("user_memberships", "assigned_by"), ("memberships", "granted_by"), ("year_end_rounds", "started_by"),
	):
		_run(cur, counts, f"{table}.{column}", f"UPDATE {table} SET {column} = NULL WHERE {column} = ANY(%s)", (ids,))
	_run(
		cur, counts, "paid_invitations.assigned_by",
		"UPDATE paid_invitations SET assigned_by = %s WHERE assigned_by = ANY(%s)", (_DELETED, ids),
	)
