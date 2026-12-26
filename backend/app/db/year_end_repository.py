"""役割: 進級・卒業の確認（year_end_rounds / year_end_responses）の永続化（#354）"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from app.core.exceptions import YearEndError
from app.core.year_end import classify, is_open
from app.db.connection import _connect, _log_db_access


def _isoformat(value: date | datetime | None) -> str | None:
	return value.isoformat() if value else None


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
				"""
				SELECT m.discord_id, p.student_number, p.grade
				FROM user_memberships m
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


def get_overview(fiscal_year: int) -> dict[str, Any]:
	"""その年度の確認の状況と、対象者・届け出をした人の一覧（未回答を含む）を返す。

	名前は guild_members の値で、サーバーを抜けた人は None になる。
	"""
	_log_db_access("get_year_end_overview", {"fiscal_year": fiscal_year})
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute("SELECT closes_on, started_at FROM year_end_rounds WHERE fiscal_year = %s", (fiscal_year,))
			round_row = cur.fetchone()
			cur.execute(
				"SELECT fiscal_year FROM year_end_rounds UNION SELECT fiscal_year FROM year_end_responses ORDER BY 1 DESC"
			)
			years = [row[0] for row in cur.fetchall()]
			cur.execute(
				"""
				SELECT r.discord_id, p.name, COALESCE(g.display_name, g.username), p.student_number, p.grade,
				       r.kind, r.grade_before, r.answer, r.after_leaving, r.answered_at,
				       ARRAY(SELECT m.membership_type FROM user_memberships m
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
	return {
		"fiscal_year": fiscal_year,
		"years": years,
		"round": None if round_row is None else {
			"closes_on": _isoformat(round_row[0]),
			"started_at": _isoformat(round_row[1]),
			"is_open": is_open(round_row[0]),
		},
		"members": [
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
				"membership_types": row[10],
			}
			for row in rows
		],
	}
