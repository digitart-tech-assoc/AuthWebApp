"""役割: 人ごとの会員種別の履歴（memberships）を、user_memberships に合わせる（#368）

権限の判定を切り替える（#369）まで、user_memberships を正とする。会員種別を変える経路は、どれも同じトランザクションで
sync_people を呼ぶため、そこから sync_memberships を呼んで両方に書く。
行は、変えた内容ではなく今の状態から決める。同じ人に何度呼んでも、結果は変わらない。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.core.grade import academic_year, graduation_year, student_number_from_email

JST = ZoneInfo("Asia/Tokyo")

# 種別を変えた経路。memberships の source（始まった経路）と end_reason（終わった経路）に入れる。
# "dev" は、本入会を試している間（dev_trial_repository）と、開発用の切り替えが DB を書き換えていたころ（#471 より前）の行
SOURCE_JOIN = "join"  # サーバーへの参加
SOURCE_REGISTRATION = "registration"  # 本入会の登録
SOURCE_MEMBER_ADD = "member_add"  # 会員管理の画面
SOURCE_ROLES_SAVE = "roles_save"  # ロール管理の画面の保存
SOURCE_YEAR_END = "year_end"  # 年度末の一括反映
SOURCE_SUB_ACCOUNT = "sub_account"  # サブアカウントの登録
SOURCE_MERGE = "merge"  # アカウントを変えた人の統合
SOURCE_EXPIRED = "expired"  # 仮会員の期限切れ
SOURCE_BACKFILL = "backfill"  # fix_membership_assignments
SOURCE_SYNC = "sync"  # 上のどれでもない（食い違いの補正）

# 人ごとの、今の会員種別。サブアカウントと former のアカウントの種別は使わない。種別がない人は、status が NULL の行になる
_DESIRED = """
	SELECT DISTINCT ON (a.person_id) a.person_id, m.membership_type AS status,
		NULLIF(NULLIF(m.assigned_by, 'P'), 'dev-switcher') AS granted_by,
		COALESCE(m.assigned_at, m.created_at, now()) AS started_at
	FROM discord_accounts a
	LEFT JOIN user_memberships m ON m.discord_id = a.discord_id AND a.account_type = 'main'
		AND m.membership_type IN ('member', 'obog', 'pre_member')
	WHERE a.person_id = ANY(%s::uuid[])
	ORDER BY a.person_id, CASE m.membership_type WHEN 'member' THEN 1 WHEN 'obog' THEN 2 WHEN 'pre_member' THEN 3 END,
		m.assigned_at, a.discord_id
"""


def pre_member_expiry(
	started_at: datetime, form_type: str | None, email: str | None, requested_at: datetime | None,
) -> datetime:
	"""仮会員の期限（その日の終わり、日本時間）を返す。規則は #362 の「仮会員の期限」。

	在学生は卒業予定年の 3 月 31 日、入学見込みは申請した年の 4 月 30 日。
	計算できない人と、始まる前の日になる人（標準の年数を超えて在学している人など）は、始まった年度の翌年度の 4 月 30 日。
	"""
	expiry = None
	year = graduation_year(student_number_from_email(email, form_type) or "")
	if year is not None:
		expiry = datetime(year, 3, 31, 23, 59, 59, tzinfo=JST)
	elif form_type == "prospective-student" and requested_at is not None:
		expiry = datetime(requested_at.astimezone(JST).year, 4, 30, 23, 59, 59, tzinfo=JST)
	if expiry is None or expiry < started_at:
		expiry = datetime(academic_year(started_at) + 1, 4, 30, 23, 59, 59, tzinfo=JST)
	return expiry.astimezone(timezone.utc)


def update_expirations(cur: Any, person_ids: list[Any]) -> int:
	"""仮会員の期限を、最後に結び付けた申請から計算し直し、変えた行数を返す。

	申請がない人は、期限がまだないときだけ入れる。保存期間を過ぎて申請を消した後に、期限が早まらないようにするため。
	"""
	if not person_ids:
		return 0
	cur.execute(
		"""
		SELECT m.id, m.started_at, m.expires_at, r.form_type, r.email, r.created_at
		FROM memberships m
		LEFT JOIN LATERAL (
			SELECT form_type, email, created_at FROM join_requests j WHERE j.person_id = m.person_id
			ORDER BY discord_linked_at DESC NULLS LAST, updated_at DESC, id LIMIT 1
		) r ON true
		WHERE m.person_id = ANY(%s::uuid[]) AND m.status = 'pre_member' AND m.ended_at IS NULL
			AND (r.form_type IS NOT NULL OR m.expires_at IS NULL)
		ORDER BY m.id
		""",
		(person_ids,),
	)
	changed = 0
	for membership_id, started_at, expires_at, form_type, email, requested_at in cur.fetchall():
		expiry = pre_member_expiry(started_at, form_type, email, requested_at)
		if expiry != expires_at:
			cur.execute("UPDATE memberships SET expires_at = %s WHERE id = %s", (expiry, membership_id))
			changed += 1
	return changed


def sync_memberships(cur: Any, discord_ids: list[str], source: str) -> tuple[int, int, int]:
	"""discord_ids の人の memberships を今の会員種別に合わせ、(始めた行, 終えた行, 期限を変えた行) の数を返す。

	種別が変わったら、前の行を終えて新しい行を始める。同じ種別のままなら、行を変えない。
	sync_people が、アカウントをロックして人と結び付けた後に呼ぶ。
	"""
	cur.execute(
		"SELECT DISTINCT person_id FROM discord_accounts WHERE discord_id = ANY(%s) AND person_id IS NOT NULL", (discord_ids,),
	)
	person_ids = [row[0] for row in cur.fetchall()]
	if not person_ids:
		return 0, 0, 0
	# 先に始まったトランザクションの now() は、待っている間に始まった行の started_at より前になることがある
	cur.execute(
		f"""
		UPDATE memberships c SET ended_at = GREATEST(now(), c.started_at), end_reason = %s
		FROM ({_DESIRED}) d
		WHERE c.person_id = d.person_id AND c.ended_at IS NULL AND c.status IS DISTINCT FROM d.status
		""",
		(source, person_ids),
	)
	ended = cur.rowcount
	cur.execute(
		f"""
		INSERT INTO memberships (person_id, status, source, granted_by, started_at)
		SELECT d.person_id, d.status, %s, d.granted_by, GREATEST(
			d.started_at, (SELECT max(p.ended_at) FROM memberships p WHERE p.person_id = d.person_id)
		)
		FROM ({_DESIRED}) d
		WHERE d.status IS NOT NULL
			AND NOT EXISTS (SELECT 1 FROM memberships c WHERE c.person_id = d.person_id AND c.ended_at IS NULL)
		""",
		(source, person_ids),
	)
	started = cur.rowcount
	return started, ended, update_expirations(cur, person_ids)


def compare_app_roles(cur: Any) -> list[tuple[str, str, str, bool]]:
	"""全アカウントの、今の権限（user_memberships）と新しい権限（account_app_roles）を返す。

	(Discord ID, 今の権限, 新しい権限, 仮会員の期限が切れているか) を、ID の順に並べる。
	今の権限の優先順位は MEMBERSHIP_PRIORITY_SQL と同じ。
	"""
	cur.execute(
		"""
		SELECT ids.discord_id, COALESCE(o.role, 'none'), COALESCE(v.app_role, 'none'), EXISTS (
			SELECT 1 FROM discord_accounts a JOIN memberships m ON m.person_id = a.person_id
			WHERE a.discord_id = ids.discord_id AND a.account_type = 'main'
				AND m.status = 'pre_member' AND m.ended_at IS NULL AND m.expires_at <= now()
		)
		FROM (SELECT discord_id FROM discord_accounts UNION SELECT discord_id FROM user_memberships) ids
		LEFT JOIN account_app_roles v ON v.discord_id = ids.discord_id
		LEFT JOIN LATERAL (
			SELECT membership_type AS role FROM user_memberships m WHERE m.discord_id = ids.discord_id
			ORDER BY array_position(ARRAY['admin', 'member', 'sub_user', 'obog', 'pre_member'], membership_type) LIMIT 1
		) o ON true
		ORDER BY ids.discord_id
		"""
	)
	return cur.fetchall()
