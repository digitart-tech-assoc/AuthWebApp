"""役割: 進級・卒業の確認（year_end_rounds / year_end_responses）の永続化（#354）"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any, Literal

from app.core.config import MembershipType
from app.core.exceptions import YearEndError
from app.core.grade import academic_year
from app.core.membership_roles import membership_role_ids
from app.core.profile_roles import grade_only_role_ids, grade_role_plan
from app.core.year_end import (
	ACTION_GRADE_UP,
	ACTION_OBOG,
	GRADUATING_KEYS,
	KIND_GRADUATING,
	classify,
	decide_action,
	is_open,
	needs_new_student_number,
)
from app.db.audit_repository import (
	ACTION_UPDATE,
	SYSTEM_DB,
	TARGET_STUDENT_PROFILE,
	AuditContext,
	AuditLog,
	insert_audit_logs,
)
from app.db.connection import _connect, _log_db_access, retry_on_deadlock
from app.db.guild_repository import member_roles_audit_logs
from app.db.membership_assignment_repository import apply_membership_changes, lock_memberships
from app.db.membership_history import SOURCE_YEAR_END
from app.db.membership_source import account_types_table
from app.db.profile_role_repository import apply_role_plans, fetch_grade_roles


def _isoformat(value: date | datetime | None) -> str | None:
	return value.isoformat() if value else None


def fetch_graduating_role_ids() -> list[str]:
	"""卒業の対象の学年（学部 4 年・修士 2 年）だけに付くロールを返す。どちらかの学年のロールがなければ空。"""
	_log_db_access("fetch_graduating_role_ids")
	with _connect() as conn:
		with conn.cursor() as cur:
			return grade_only_role_ids(GRADUATING_KEYS, fetch_grade_roles(cur, frozenset()))


def start_round(fiscal_year: int, closes_on: date, started_by: str | None) -> int:
	"""その年度の確認を始め、今の会員を対象者として保存する。対象者の人数を返す。

	学年は後から変わりうるため、始めたときの区分と学年を保存する。
	すでに退学・転出を届け出ている人（#357）の回答は残す。
	"""
	_log_db_access("start_round", {"fiscal_year": fiscal_year})
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				INSERT INTO year_end_rounds (fiscal_year, closes_on, started_by) VALUES (%s, %s, %s)
				ON CONFLICT (fiscal_year) DO NOTHING
				""",
				(fiscal_year, closes_on, started_by),
			)
			if cur.rowcount == 0:
				raise YearEndError("already_started")
			cur.execute(
				f"""
				SELECT m.discord_id, p.student_number, p.grade
				FROM {account_types_table("m")}
				LEFT JOIN student_profiles p ON p.discord_id = m.discord_id
				WHERE m.membership_type = 'member'
				ORDER BY m.discord_id
				"""
			)
			members = cur.fetchall()
			for discord_id, student_number, grade in members:
				cur.execute(
					"""
					INSERT INTO year_end_responses (fiscal_year, discord_id, kind, grade_before)
					VALUES (%s, %s, %s, %s)
					ON CONFLICT (fiscal_year, discord_id)
					DO UPDATE SET kind = EXCLUDED.kind, grade_before = EXCLUDED.grade_before
					""",
					(fiscal_year, discord_id, classify(student_number, grade), grade),
				)
			conn.commit()
	return len(members)


def _plan_token(actions: list[tuple[str, str | None, int | None]]) -> str:
	"""反映する内容（変更する人・変更の種類・今の学年）を表す値。画面で確認した内容から変わっていないかを確かめるために使う。"""
	changes = sorted(action for action in actions if action[1] in (ACTION_OBOG, ACTION_GRADE_UP))
	return hashlib.sha256(json.dumps(changes).encode()).hexdigest()


def _fetch_untargeted(cur: Any, fiscal_year: int) -> list[dict[str, Any]]:
	"""確認を始めた後に会員になり、対象者にも届け出をした人にも入っていない、今の会員を返す。会員になった順。"""
	cur.execute(
		f"""
		SELECT m.discord_id, p.name, COALESCE(g.display_name, g.username), p.student_number, p.grade, m.assigned_at
		FROM {account_types_table("m")}
		LEFT JOIN student_profiles p ON p.discord_id = m.discord_id
		LEFT JOIN guild_members g ON g.user_id = m.discord_id
		WHERE m.membership_type = 'member' AND NOT EXISTS (
			SELECT 1 FROM year_end_responses r WHERE r.fiscal_year = %s AND r.discord_id = m.discord_id
		)
		ORDER BY m.assigned_at, m.discord_id
		""",
		(fiscal_year,),
	)
	return [
		{
			"discord_id": row[0],
			"name": row[1],
			"discord_name": row[2],
			"student_number": row[3],
			"grade": row[4],
			"member_since": _isoformat(row[5]),
		}
		for row in cur.fetchall()
	]


def get_overview(fiscal_year: int) -> dict[str, Any]:
	"""その年度の確認の状況と、対象者・届け出をした人の一覧（未回答を含む）を返す。

	名前は guild_members の値で、サーバーを抜けた人は None になる。
	untargeted（対象に入っていない会員）は、確認を始めた、今の年度と前の年度だけで調べる。それより古い年度では、
	後の年度に入会した人ばかりになるため空にする。
	"""
	_log_db_access("get_year_end_overview", {"fiscal_year": fiscal_year})
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				SELECT closes_on, started_at, notice_message_id IS NOT NULL AND question_message_id IS NOT NULL
				FROM year_end_rounds WHERE fiscal_year = %s
				""",
				(fiscal_year,),
			)
			round_row = cur.fetchone()
			cur.execute(
				"SELECT fiscal_year FROM year_end_rounds UNION SELECT fiscal_year FROM year_end_responses ORDER BY 1 DESC"
			)
			years = [row[0] for row in cur.fetchall()]
			cur.execute(
				f"""
				SELECT r.discord_id, p.name, COALESCE(g.display_name, g.username), p.student_number, p.grade,
				       r.kind, r.grade_before, r.answer, r.after_leaving, r.answered_at, r.applied_at IS NOT NULL,
				       ARRAY(SELECT m.membership_type FROM {account_types_table("m")}
				             WHERE m.discord_id = r.discord_id ORDER BY m.membership_type)
				FROM year_end_responses r
				LEFT JOIN student_profiles p ON p.discord_id = r.discord_id
				LEFT JOIN guild_members g ON g.user_id = r.discord_id
				WHERE r.fiscal_year = %s
				ORDER BY p.student_number NULLS LAST, r.discord_id
				""",
				(fiscal_year,),
			)
			rows = cur.fetchall()
			has_untargeted = round_row is not None and fiscal_year >= academic_year() - 1
			untargeted = _fetch_untargeted(cur, fiscal_year) if has_untargeted else []
	members = [
		{
			"discord_id": row[0],
			"name": row[1],
			"discord_name": row[2],
			"student_number": row[3],
			"grade": row[4],
			"kind": row[5],
			"grade_before": row[6],
			"answer": row[7],
			"after_leaving": row[8],
			"answered_at": _isoformat(row[9]),
			"membership_types": row[11],
			"needs_new_student_number": MembershipType.MEMBER in row[11] and needs_new_student_number(
				answer=row[7], student_number=row[3], grade_before=row[6], grade=row[4],
			),
			# 反映していない人のうち、会員でなくなった人は反映の対象にならない
			"action": decide_action(
				kind=row[5], answer=row[7], student_number=row[3], grade_before=row[6], grade=row[4], is_applied=row[10],
			) if row[10] or MembershipType.MEMBER in row[11] else None,
		}
		for row in rows
	]
	return {
		"fiscal_year": fiscal_year,
		"plan_token": _plan_token([(m["discord_id"], m["action"], m["grade"]) for m in members]),
		"years": years,
		"round": None if round_row is None else {
			"closes_on": _isoformat(round_row[0]),
			"started_at": _isoformat(round_row[1]),
			"is_open": is_open(round_row[0]),
			"posted": round_row[2],
		},
		"members": members,
		"untargeted": untargeted,
	}


def claim_posting(fiscal_year: int) -> dict[str, Any]:
	"""Discord への投稿を始める印を付け、締め切りと投稿済みのメッセージを返す。

	同時に 2 つの処理が投稿しないよう、印が付いている間は YearEndError にする。
	処理が途中で落ちて印が残った場合に備え、5 分たった印は無視する。
	"""
	_log_db_access("claim_posting", {"fiscal_year": fiscal_year})
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				UPDATE year_end_rounds SET posting_at = now()
				WHERE fiscal_year = %s AND (posting_at IS NULL OR posting_at < now() - interval '5 minutes')
				RETURNING closes_on, notice_message_id, question_message_id
				""",
				(fiscal_year,),
			)
			row = cur.fetchone()
			if row is None:
				cur.execute("SELECT 1 FROM year_end_rounds WHERE fiscal_year = %s", (fiscal_year,))
				raise YearEndError("not_started" if cur.fetchone() is None else "already_posting")
			if not is_open(row[0]):
				raise YearEndError("closed")
			conn.commit()
	return {"closes_on": row[0], "notice_message_id": row[1], "question_message_id": row[2]}


def save_posted(fiscal_year: int, message: Literal["notice", "question"], message_id: str) -> None:
	"""投稿したメッセージの ID を保存する。"""
	column = {"notice": "notice_message_id", "question": "question_message_id"}[message]
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(f"UPDATE year_end_rounds SET {column} = %s WHERE fiscal_year = %s", (message_id, fiscal_year))
			conn.commit()


def release_posting(fiscal_year: int) -> None:
	"""claim_posting で付けた印を外す。"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute("UPDATE year_end_rounds SET posting_at = NULL WHERE fiscal_year = %s", (fiscal_year,))
			conn.commit()


def save_button_answer(fiscal_year: int, discord_id: str, answer: str) -> None:
	"""卒業の対象者がボタンで選んだ回答を保存する。締め切りまでは上書きできる。

	対象者でない人（確認の途中で会員でなくなった人を含む）と、締め切りの後の回答は YearEndError にする。
	"""
	_log_db_access("save_button_answer", {"fiscal_year": fiscal_year})
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute("SELECT closes_on FROM year_end_rounds WHERE fiscal_year = %s", (fiscal_year,))
			row = cur.fetchone()
			if row is None or not is_open(row[0]):
				raise YearEndError("closed")
			cur.execute(
				f"""
				UPDATE year_end_responses r SET answer = %s, after_leaving = NULL, answered_at = now()
				WHERE r.fiscal_year = %s AND r.discord_id = %s AND r.kind = %s
				  AND EXISTS (SELECT 1 FROM {account_types_table("m")}
				              WHERE m.discord_id = r.discord_id AND m.membership_type = 'member')
				""",
				(answer, fiscal_year, discord_id, KIND_GRADUATING),
			)
			if cur.rowcount == 0:
				raise YearEndError("not_target")
			conn.commit()


def _is_member(cur: Any, discord_id: str) -> bool:
	cur.execute(
		f"SELECT 1 FROM {account_types_table()} WHERE discord_id = %s AND membership_type = 'member'", (discord_id,),
	)
	return cur.fetchone() is not None


def _own_round(cur: Any, discord_id: str, review_year: int, leave_year: int) -> tuple[int, date | None, bool]:
	"""本人の回答を扱う年度と、締め切り、受付中かを返す。

	受付中ならその年度とする。受付期間の外で扱うのは退学・転出の届け出だけで、すでに届け出ていれば、
	年度が変わっても取り消せるようその年度（複数あれば新しいほう）、なければ今日の年度（leave_year）とする。
	"""
	cur.execute("SELECT closes_on FROM year_end_rounds WHERE fiscal_year = %s", (review_year,))
	row = cur.fetchone()
	closes_on = row[0] if row else None
	opened = is_open(closes_on)
	if opened:
		return review_year, closes_on, True
	cur.execute(
		"""
		SELECT fiscal_year FROM year_end_responses WHERE discord_id = %s AND answer = 'leave'
		ORDER BY fiscal_year DESC LIMIT 1
		""",
		(discord_id,),
	)
	row = cur.fetchone()
	return (row[0] if row else leave_year), closes_on, False


def get_own_answer(review_year: int, leave_year: int, discord_id: str) -> dict[str, Any]:
	"""本人の回答と、受付の状況を返す。"""
	_log_db_access("get_own_answer", {"review_year": review_year, "leave_year": leave_year})
	with _connect() as conn:
		with conn.cursor() as cur:
			is_member = _is_member(cur, discord_id)
			fiscal_year, closes_on, opened = _own_round(cur, discord_id, review_year, leave_year)
			cur.execute(
				"SELECT answer, after_leaving FROM year_end_responses WHERE fiscal_year = %s AND discord_id = %s",
				(fiscal_year, discord_id),
			)
			answer = cur.fetchone() or (None, None)
	return {
		"fiscal_year": fiscal_year,
		"is_member": is_member,
		"closes_on": _isoformat(closes_on),
		"is_open": opened,
		"answer": answer[0],
		"after_leaving": answer[1],
	}


def save_own_answer(
	review_year: int, leave_year: int, discord_id: str, answer: str | None, after_leaving: str | None,
) -> bool:
	"""本人の届け出を保存する。answer が None なら、出した回答を取り消して未回答に戻す。

	締め切り後の退学・転出の届け出は、締め切りまでに出した回答を残しておき、取り消したらその回答に戻す。
	受付期間の外で出せるのは、退学・転出（leave）とその取り消しだけ。ほかの届け出と、会員でない人の届け出は YearEndError にする。
	確認を始めた後に会員になった人や、確認を始めていない年度にも出せるよう、行がなければ作る（区分は付けない）。
	退学・転出を新しく届け出たか、今後の扱いを変えたときに True を返す（管理者に知らせるため）。
	"""
	_log_db_access("save_own_answer", {"review_year": review_year, "leave_year": leave_year})
	with _connect() as conn:
		with conn.cursor() as cur:
			if not _is_member(cur, discord_id):
				raise YearEndError("not_member")
			fiscal_year, _, opened = _own_round(cur, discord_id, review_year, leave_year)
			cur.execute(
				"""
				SELECT answer, after_leaving, answered_at, answer_before_leave, answered_at_before_leave
				FROM year_end_responses WHERE fiscal_year = %s AND discord_id = %s FOR UPDATE
				""",
				(fiscal_year, discord_id),
			)
			before = cur.fetchone() or (None,) * 5
			if not opened and (answer or before[0]) != "leave":
				raise YearEndError("closed")
			new_answer, answered_at = answer, datetime.now(timezone.utc) if answer else None
			kept = (None, None)
			if not opened:
				original = before[3:] if before[0] == "leave" else (before[0], before[2])
				if answer == "leave":
					kept = original
				else:
					new_answer, answered_at = original
			cur.execute(
				"""
				INSERT INTO year_end_responses (
					fiscal_year, discord_id, answer, after_leaving, answered_at, answer_before_leave, answered_at_before_leave
				)
				VALUES (%s, %s, %s, %s, %s, %s, %s)
				ON CONFLICT (fiscal_year, discord_id) DO UPDATE
				SET answer = EXCLUDED.answer, after_leaving = EXCLUDED.after_leaving, answered_at = EXCLUDED.answered_at,
				    answer_before_leave = EXCLUDED.answer_before_leave,
				    answered_at_before_leave = EXCLUDED.answered_at_before_leave
				""",
				(fiscal_year, discord_id, new_answer, after_leaving, answered_at, *kept),
			)
			conn.commit()
	return answer == "leave" and before[:2] != (answer, after_leaving)


def count_pending_leaves() -> list[dict[str, int]]:
	"""退学・転出を届け出て、まだ会員のままの人の数を、年度ごとに返す。"""
	_log_db_access("count_pending_leaves")
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				f"""
				SELECT r.fiscal_year, count(*) FROM year_end_responses r
				WHERE r.answer = 'leave' AND EXISTS (
					SELECT 1 FROM {account_types_table("m")}
					WHERE m.discord_id = r.discord_id AND m.membership_type = 'member'
				)
				GROUP BY r.fiscal_year ORDER BY r.fiscal_year DESC
				"""
			)
			return [{"fiscal_year": row[0], "count": row[1]} for row in cur.fetchall()]


def _convert_to_obog(
	cur: Any, discord_ids: list[str], audit: AuditContext, unmanageable_role_ids: frozenset[str],
) -> None:
	"""会員のロールの割当を OB/OG に変え、会員種別も合わせる。学年のロールは外し、学部学科のロールは残す。

	本入会の後も仮会員の行か割当が残っていれば、それも外す（残すと 1 人 1 種別にならず、全員の反映が失敗するため。#368）。
	"""
	role_ids = membership_role_ids()
	old_role_ids = [*role_ids[MembershipType.MEMBER], *role_ids[MembershipType.PRE_MEMBER]]
	obog_role_ids = role_ids[MembershipType.OBOG]
	if not obog_role_ids:
		raise YearEndError("obog_role_not_configured")
	for discord_id in discord_ids:
		added, removed = [], []
		for role_id in old_role_ids:
			cur.execute("DELETE FROM role_member_assignments WHERE role_id = %s AND user_id = %s", (role_id, discord_id))
			if cur.rowcount > 0:
				removed.append(role_id)
		for role_id in obog_role_ids:
			cur.execute(
				"INSERT INTO role_member_assignments (role_id, user_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
				(role_id, discord_id),
			)
			if cur.rowcount > 0:
				added.append(role_id)
		insert_audit_logs(cur, audit, member_roles_audit_logs(discord_id, added, removed))
	# 割当がもとから正しかった人の種別も更新されるよう、全員を変更として渡す（種別は今の割当から決まる）
	apply_membership_changes(
		cur,
		{
			**{role_id: ([], discord_ids) for role_id in old_role_ids},
			**{role_id: (discord_ids, []) for role_id in obog_role_ids},
		},
		audit,
		unmanageable_role_ids=unmanageable_role_ids,
		source=SOURCE_YEAR_END,
	)


@retry_on_deadlock
def apply_round(
	fiscal_year: int, plan_token: str, audit: AuditContext, unmanageable_role_ids: frozenset[str] = frozenset(),
) -> dict[str, int]:
	"""締め切った確認の回答を、1 つのトランザクションで反映する。変更した人数を返す。

	Discord のロールは変えない（割当だけを変え、次の push で反映する）。
	変更した人には applied_at を付けるため、同じ年度に 2 回実行しても、2 回目は変更しない。
	画面で確認した内容（plan_token）から変わっていたら、何も変えずに YearEndError にする。
	unmanageable_role_ids（Bot が操作できないロール）は、学年のロールの付け外しの対象から除く（#418）。
	OB/OG にする人がサブアカウントでもあるなど、会員種別が成り立たない人がいたら、何も変えずに MembershipAssignmentError にする。
	"""
	_log_db_access("apply_round", {"fiscal_year": fiscal_year})
	with _connect() as conn:
		with conn.cursor() as cur:
			lock_memberships(cur)
			cur.execute("SELECT closes_on FROM year_end_rounds WHERE fiscal_year = %s FOR UPDATE", (fiscal_year,))
			round_row = cur.fetchone()
			if round_row is None:
				raise YearEndError("not_started")
			if is_open(round_row[0]):
				raise YearEndError("still_open")
			cur.execute(
				"""
				SELECT r.discord_id, r.kind, r.answer, p.student_number, r.grade_before, p.grade
				FROM year_end_responses r
				LEFT JOIN student_profiles p ON p.discord_id = r.discord_id
				WHERE r.fiscal_year = %s AND r.applied_at IS NULL AND EXISTS (
					SELECT 1 FROM user_memberships m WHERE m.discord_id = r.discord_id AND m.membership_type = 'member'
				)
				ORDER BY r.discord_id
				FOR UPDATE OF r
				""",
				(fiscal_year,),
			)
			members = {row[0]: row for row in cur.fetchall()}
			actions = {
				discord_id: decide_action(
					kind=row[1], answer=row[2], student_number=row[3], grade_before=row[4], grade=row[5], is_applied=False,
				)
				for discord_id, row in members.items()
			}
			if _plan_token([(discord_id, action, members[discord_id][5]) for discord_id, action in actions.items()]) != plan_token:
				raise YearEndError("plan_changed")

			obog = [discord_id for discord_id, action in actions.items() if action == ACTION_OBOG]
			grade_up = [discord_id for discord_id, action in actions.items() if action == ACTION_GRADE_UP]
			if obog:
				_convert_to_obog(cur, obog, audit, unmanageable_role_ids)
			grade_roles = fetch_grade_roles(cur, unmanageable_role_ids)
			for discord_id in grade_up:
				_, _, _, student_number, _, grade = members[discord_id]
				cur.execute(
					"UPDATE student_profiles SET grade = %s, updated_at = now() WHERE discord_id = %s AND grade = %s",
					(grade + 1, discord_id, grade),
				)
				if cur.rowcount == 0:
					# 読んだ後に本人が学年を変えた
					raise YearEndError("plan_changed")
				insert_audit_logs(cur, audit, [AuditLog(
					SYSTEM_DB, TARGET_STUDENT_PROFILE, discord_id, ACTION_UPDATE, {"grade": grade}, {"grade": grade + 1},
				)])
				plan = grade_role_plan(student_number, grade + 1, grade_roles)
				if plan is not None:
					apply_role_plans(cur, discord_id, [plan], audit)
			cur.execute(
				"UPDATE year_end_responses SET applied_at = now() WHERE fiscal_year = %s AND discord_id = ANY(%s)",
				(fiscal_year, [*obog, *grade_up]),
			)
			conn.commit()
	return {"obog": len(obog), "grade_up": len(grade_up)}
