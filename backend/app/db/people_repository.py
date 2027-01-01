"""役割: 人（people）と Discord アカウント（discord_accounts）を、今のテーブルの内容に合わせる（#364）

会員の情報を「人」の単位に移す途中のため、user_memberships などの今のテーブルを正とする。
今のテーブルを変える処理は、同じトランザクションの最後に sync_people を呼び、変わった人の行を合わせる。
読み取りに使うのは、支払い（payments。#365）と、申請・アンケート（#366）の人を求めるときだけ。

行は、変えた内容ではなく今のテーブルの状態から決める。同じ人に何度呼んでも、結果は変わらない。
例外は people.withdrawn_at で、「会員種別を失ったこと」は状態だけでは分からないため、呼び出し元が lost_ids で伝える。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.db.membership_history import SOURCE_SYNC, sync_memberships, update_expirations

# 参加した日時。Discord の値があれば使う。なければ、参加中なら今の値を残し、戻ってきた人は現在の日時にする
_JOINED_AT = "COALESCE({value}, CASE WHEN a.left_at IS NULL THEN a.joined_at END, now())"

# 人と結び付ける会員種別（admin だけの人と、サブアカウントは含めない）
_PERSON_TYPES = "('member', 'obog', 'pre_member')"


@dataclass(frozen=True)
class PeopleSyncResult:
	"""変えた行の数。"""

	accounts_added: int
	accounts_updated: int
	subs_released: int
	people_added: int
	subs_linked: int
	records_linked: int
	people_removed: int
	people_restored: int
	memberships_started: int
	memberships_ended: int
	expirations_changed: int


def _ensure_and_lock_accounts(cur: Any, discord_ids: list[str]) -> int:
	"""アカウントの行を用意してロックし、追加した行数を返す。

	並行する処理が、同じアカウントに人を 2 つ作らないようにする。デッドロックを避けるため、ID の順に処理する。
	"""
	cur.execute(
		"""
		INSERT INTO discord_accounts (discord_id)
		SELECT id FROM unnest(%s::text[]) AS t(id) ORDER BY id
		ON CONFLICT (discord_id) DO NOTHING
		""",
		(discord_ids,),
	)
	added = cur.rowcount
	cur.execute(
		"SELECT 1 FROM discord_accounts WHERE discord_id = ANY(%s) ORDER BY discord_id FOR UPDATE", (discord_ids,),
	)
	return added


# 確認済みの大学メールが一致する申請を、プロフィールの人に結び付ける。1 人に決まるものだけを対象にする
_LINK_REQUESTS_BY_EMAIL = """
	UPDATE join_requests j SET person_id = a.person_id
	FROM student_profiles p JOIN discord_accounts a ON a.discord_id = p.discord_id
	WHERE {condition} AND a.person_id IS NOT NULL AND j.person_id IS NULL AND j.discord_id IS NULL
		AND j.status = 'verified' AND p.email_verified AND lower(p.email_aoyama) = lower(j.email)
		AND NOT EXISTS (
			SELECT 1 FROM student_profiles o
			WHERE o.id <> p.id AND o.email_verified AND lower(o.email_aoyama) = lower(j.email)
		)
"""


def _link_records(cur: Any, discord_ids: list[str]) -> int:
	"""プロフィール・申請・アンケートの person_id を、アカウントの人に合わせ、変えた行数を返す（#366）。"""
	linked = 0
	for table in ("student_profiles", "join_requests"):
		cur.execute(
			f"""
			UPDATE {table} r SET person_id = a.person_id
			FROM discord_accounts a
			WHERE a.discord_id = ANY(%s) AND r.discord_id = a.discord_id
				AND a.person_id IS NOT NULL AND r.person_id IS DISTINCT FROM a.person_id
			""",
			(discord_ids,),
		)
		linked += cur.rowcount
	cur.execute(_LINK_REQUESTS_BY_EMAIL.format(condition="a.discord_id = ANY(%s)"), (discord_ids,))
	linked += cur.rowcount
	# 古いコードが保存した回答。同じ版の回答が 2 件以上あれば、最後の回答だけを結び付ける
	cur.execute(
		"""
		UPDATE member_survey_responses s SET person_id = a.person_id
		FROM student_profiles p JOIN discord_accounts a ON a.discord_id = p.discord_id
		WHERE a.discord_id = ANY(%s) AND a.person_id IS NOT NULL AND s.person_id IS NULL AND s.profile_id = p.id
			AND NOT EXISTS (
				SELECT 1 FROM member_survey_responses o
				WHERE o.survey_version = s.survey_version
					AND (o.person_id = a.person_id OR (o.profile_id = s.profile_id AND o.id > s.id))
			)
		""",
		(discord_ids,),
	)
	return linked + cur.rowcount


def link_verified_request(cur: Any, join_request_id: str) -> None:
	"""メールの確認が済んだ申請を、同じ大学メールを登録している人に結び付ける（呼び出し元のトランザクション。#366）。

	申請し直して区分が変わることがあるため、結び付いた人の仮会員の期限も計算し直す（#368）。
	"""
	cur.execute(_LINK_REQUESTS_BY_EMAIL.format(condition="j.id = %s"), (join_request_id,))
	cur.execute("SELECT person_id FROM join_requests WHERE id = %s AND person_id IS NOT NULL", (join_request_id,))
	row = cur.fetchone()
	if row is not None:
		update_expirations(cur, [row[0]])


def _move_records(cur: Any, discord_ids: list[str], person_ids: list[Any], source: str) -> None:
	"""アカウントがなくなった人の支払い・申請・アンケート・認証コード・会員種別の履歴を、アカウントの今の人（持ち主）に移す。"""
	moved = """
		unnest(%s::text[], %s::uuid[]) AS t(discord_id, person_id)
		JOIN discord_accounts a ON a.discord_id = t.discord_id
		WHERE r.person_id = t.person_id
			AND NOT EXISTS (SELECT 1 FROM discord_accounts x WHERE x.person_id = t.person_id)
	"""
	# 持ち主が同じ版に答えていれば、持ち主の回答を残す（1 人・1 版につき 1 件のため）
	cur.execute(
		f"""
		DELETE FROM member_survey_responses r USING {moved}
			AND EXISTS (
				SELECT 1 FROM member_survey_responses o
				WHERE o.person_id = a.person_id AND o.survey_version = r.survey_version
			)
		""",
		(discord_ids, person_ids),
	)
	# サブアカウントにできるのは有効な支払いのない人だけなので、移る支払いは取り消したものだけ
	for table in ("payments", "join_requests", "member_survey_responses", "email_verifications"):
		cur.execute(f"UPDATE {table} r SET person_id = a.person_id FROM {moved}", (discord_ids, person_ids))
	# 有効な会員種別は持ち主のものだけなので、終えてから移す
	cur.execute(
		f"""
		UPDATE memberships r SET person_id = a.person_id, ended_at = COALESCE(r.ended_at, GREATEST(now(), r.started_at)),
			end_reason = COALESCE(r.end_reason, %s)
		FROM {moved}
		""",
		(source, discord_ids, person_ids),
	)


def sync_people(
	cur: Any, discord_ids: Iterable[str], lost_ids: Iterable[str] = (), *, source: str = SOURCE_SYNC,
) -> PeopleSyncResult | None:
	"""呼び出し元のトランザクションで、discord_ids の人とアカウントの行を、今のテーブルに合わせる。

	- 会員種別・プロフィール・申請のどれかがあり、人のいないアカウントに、人を作る（支払いは、記録するときに作る）
	- 持ち主のいるサブアカウントを、持ち主の人に付け替える。アカウントがなくなった人は、支払い・申請・アンケート・認証コード・会員種別の履歴を持ち主に移して消す
	- サブアカウントでなくなったら、持ち主の人から外す
	- former のアカウントの種別と人は変えない
	- プロフィール・申請・アンケートを、アカウントの人に結び付ける
	- 人ごとの会員種別の履歴（memberships）を、今の会員種別に合わせる（#368）
	lost_ids は、会員種別を失った人。ほかに会員種別がなければ、people.withdrawn_at を入れる。
	ただし、サブアカウントを外した人は、持ち主も会員でなくなったときだけ入れる。
	source は種別を変えた経路で、memberships に残す（membership_history の SOURCE_*）。
	会員種別を変える処理では、今のテーブルを変えた後に呼ぶこと。
	"""
	ids = sorted(set(discord_ids))
	if not ids:
		return None
	cur.execute(
		"SELECT owner_discord_id FROM user_memberships WHERE discord_id = ANY(%s) AND owner_discord_id IS NOT NULL",
		(ids,),
	)
	ids = sorted({*ids, *(row[0] for row in cur.fetchall())})
	accounts_added = _ensure_and_lock_accounts(cur, ids)

	# 管理者・名前。guild_members にいる人は、サーバーに参加中とする
	cur.execute(
		f"""
		UPDATE discord_accounts a SET
			is_admin = s.is_admin,
			username = COALESCE(s.username, a.username),
			display_name = CASE WHEN s.in_guild THEN s.display_name ELSE a.display_name END,
			avatar = CASE WHEN s.in_guild THEN s.avatar ELSE a.avatar END,
			joined_at = CASE WHEN s.in_guild THEN {_JOINED_AT.format(value="NULL")} ELSE a.joined_at END,
			left_at = CASE WHEN s.in_guild THEN NULL ELSE a.left_at END,
			updated_at = now()
		FROM (
			SELECT t.id, g.username, g.display_name, g.avatar, g.user_id IS NOT NULL AS in_guild,
				EXISTS (
					SELECT 1 FROM user_memberships m WHERE m.discord_id = t.id AND m.membership_type = 'admin'
				) AS is_admin
			FROM unnest(%s::text[]) AS t(id)
			LEFT JOIN guild_members g ON g.user_id = t.id
		) AS s
		WHERE a.discord_id = s.id AND (
			a.is_admin <> s.is_admin
			OR (s.in_guild AND (
				(a.username, a.display_name, a.avatar) IS DISTINCT FROM (s.username, s.display_name, s.avatar)
				OR a.joined_at IS NULL OR a.left_at IS NOT NULL
			))
		)
		""",
		(ids,),
	)
	accounts_updated = cur.rowcount

	# サブアカウントでなくなっても、持ち主が会員のままなら退会ではない。持ち主の人から外す前に調べる
	cur.execute(
		f"""
		SELECT a.discord_id FROM discord_accounts a
		WHERE a.discord_id = ANY(%s) AND a.account_type = 'sub' AND EXISTS (
			SELECT 1 FROM discord_accounts o JOIN user_memberships m ON m.discord_id = o.discord_id
			WHERE o.person_id = a.person_id AND m.membership_type IN {_PERSON_TYPES}
		)
		""",
		(ids,),
	)
	subs_of_members = {row[0] for row in cur.fetchall()}
	cur.execute(
		"""
		UPDATE discord_accounts a SET account_type = 'main', person_id = NULL, updated_at = now()
		WHERE a.discord_id = ANY(%s) AND a.account_type = 'sub' AND NOT EXISTS (
			SELECT 1 FROM user_memberships m WHERE m.discord_id = a.discord_id AND m.owner_discord_id IS NOT NULL
		)
		""",
		(ids,),
	)
	subs_released = cur.rowcount

	cur.execute(
		"""
		WITH targets AS MATERIALIZED (
			SELECT a.discord_id, gen_random_uuid() AS person_id
			FROM discord_accounts a
			WHERE a.discord_id = ANY(%s) AND a.person_id IS NULL AND NOT EXISTS (
				SELECT 1 FROM user_memberships m WHERE m.discord_id = a.discord_id AND m.membership_type = 'sub_user'
			) AND (
				EXISTS (SELECT 1 FROM user_memberships m WHERE m.discord_id = a.discord_id AND m.membership_type <> 'admin')
				OR EXISTS (SELECT 1 FROM user_memberships m WHERE m.owner_discord_id = a.discord_id)
				OR EXISTS (SELECT 1 FROM student_profiles p WHERE p.discord_id = a.discord_id)
				OR EXISTS (SELECT 1 FROM join_requests j WHERE j.discord_id = a.discord_id)
			)
		), inserted AS (
			INSERT INTO people (id) SELECT person_id FROM targets
		)
		UPDATE discord_accounts a SET person_id = t.person_id, updated_at = now()
		FROM targets t WHERE a.discord_id = t.discord_id
		""",
		(ids,),
	)
	people_added = cur.rowcount

	# サブアカウントに付け替える前の人（参加したときに作られた人）を控え、アカウントがなくなったら消す
	cur.execute(
		"""
		SELECT a.discord_id, a.person_id FROM discord_accounts a
		JOIN user_memberships m ON m.discord_id = a.discord_id AND m.owner_discord_id IS NOT NULL
		WHERE a.discord_id = ANY(%s) AND a.person_id IS NOT NULL AND a.account_type <> 'former'
		""",
		(ids,),
	)
	previous_people = cur.fetchall()
	cur.execute(
		"""
		UPDATE discord_accounts a SET account_type = 'sub', person_id = o.person_id, updated_at = now()
		FROM user_memberships m
		JOIN discord_accounts o ON o.discord_id = m.owner_discord_id
		WHERE a.discord_id = ANY(%s) AND m.discord_id = a.discord_id
			AND a.account_type <> 'former' AND o.person_id IS NOT NULL
			AND (a.account_type <> 'sub' OR a.person_id IS DISTINCT FROM o.person_id)
		""",
		(ids,),
	)
	subs_linked = cur.rowcount
	records_linked = _link_records(cur, ids)
	people_removed = 0
	if previous_people:
		moved_ids, person_ids = [row[0] for row in previous_people], [row[1] for row in previous_people]
		_move_records(cur, moved_ids, person_ids, source)
		cur.execute(
			"""
			DELETE FROM people p
			WHERE p.id = ANY(%s) AND NOT EXISTS (SELECT 1 FROM discord_accounts a WHERE a.person_id = p.id)
			""",
			(person_ids,),
		)
		people_removed = cur.rowcount

	cur.execute(
		f"""
		UPDATE people p SET withdrawn_at = NULL
		WHERE p.withdrawn_at IS NOT NULL
			AND p.id IN (SELECT person_id FROM discord_accounts WHERE discord_id = ANY(%s))
			AND EXISTS (
				SELECT 1 FROM discord_accounts a JOIN user_memberships m ON m.discord_id = a.discord_id
				WHERE a.person_id = p.id AND m.membership_type IN {_PERSON_TYPES}
			)
		""",
		(ids,),
	)
	people_restored = cur.rowcount
	lost = sorted(set(lost_ids) - subs_of_members)
	if lost:
		cur.execute(
			f"""
			UPDATE people p SET withdrawn_at = now()
			WHERE p.withdrawn_at IS NULL
				AND p.id IN (SELECT person_id FROM discord_accounts WHERE discord_id = ANY(%s) AND account_type <> 'sub')
				AND NOT EXISTS (
					SELECT 1 FROM discord_accounts a JOIN user_memberships m ON m.discord_id = a.discord_id
					WHERE a.person_id = p.id AND m.membership_type IN {_PERSON_TYPES}
				)
			""",
			(lost,),
		)
	memberships = sync_memberships(cur, ids, source)
	return PeopleSyncResult(
		accounts_added, accounts_updated, subs_released, people_added, subs_linked, records_linked,
		people_removed, people_restored, *memberships,
	)


def ensure_person(cur: Any, discord_id: str) -> Any:
	"""アカウントの人の ID を返す。人がいなければ作る（呼び出し元のトランザクション）。"""
	_ensure_and_lock_accounts(cur, [discord_id])
	cur.execute("SELECT person_id FROM discord_accounts WHERE discord_id = %s", (discord_id,))
	person_id = cur.fetchone()[0]
	if person_id is None:
		cur.execute("INSERT INTO people DEFAULT VALUES RETURNING id")
		person_id = cur.fetchone()[0]
		cur.execute(
			"UPDATE discord_accounts SET person_id = %s, updated_at = now() WHERE discord_id = %s", (person_id, discord_id),
		)
	return person_id


def has_active_payment(cur: Any, discord_id: str, *, lock: bool = False) -> bool:
	"""アカウントの人に、取り消していない支払いがあるか（サブアカウントなら、持ち主の支払い。#365）。

	lock が True なら、呼び出し元のトランザクションが終わるまで、支払いの取り消しを待たせる。
	"""
	cur.execute(
		f"""
		SELECT 1 FROM payments p JOIN discord_accounts a ON a.person_id = p.person_id
		WHERE a.discord_id = %s AND p.voided_at IS NULL {"FOR SHARE OF p" if lock else ""}
		""",
		(discord_id,),
	)
	return cur.fetchone() is not None


def mark_account_joined(cur: Any, discord_id: str) -> None:
	"""サーバーに参加したアカウントを、参加中にする（呼び出し元のトランザクション）。

	guild_members は次の「Discord から同期」まで変わらないため、参加の通知を受けたときに呼ぶ。
	sync_people も呼ぶときは、その後に呼ぶ（持ち主の行も含めて ID の順にロックし、デッドロックを避けるため）。
	"""
	_ensure_and_lock_accounts(cur, [discord_id])
	cur.execute(
		f"""
		UPDATE discord_accounts a SET joined_at = {_JOINED_AT.format(value="NULL")}, left_at = NULL, updated_at = now()
		WHERE a.discord_id = %s AND (a.joined_at IS NULL OR a.left_at IS NOT NULL)
		""",
		(discord_id,),
	)


def save_guild_accounts(cur: Any, members: list[dict[str, Any]]) -> None:
	"""サーバーにいる全員のアカウントを保存し、いなくなった人に left_at を入れる（呼び出し元のトランザクション）。

	members には必ず全メンバーを、user_id の重複なしで渡すこと。joined_at は Discord の参加日時（ISO 8601）。
	"""
	ids = [m["user_id"] for m in members]
	cur.execute(
		"""
		SELECT discord_id FROM discord_accounts
		WHERE discord_id <> ALL(%s) AND joined_at IS NOT NULL AND left_at IS NULL
		""",
		(ids,),
	)
	left_ids = [row[0] for row in cur.fetchall()]
	# いなくなった人の行も一緒に、ID の順にロックする（後から別にロックすると、sync_people とデッドロックしうる）
	_ensure_and_lock_accounts(cur, sorted([*ids, *left_ids]))
	cur.execute(
		f"""
		UPDATE discord_accounts a SET
			username = v.username, display_name = v.display_name, avatar = v.avatar,
			joined_at = {_JOINED_AT.format(value="v.joined_at")}, left_at = NULL, updated_at = now()
		FROM unnest(%s::text[], %s::text[], %s::text[], %s::text[], %s::timestamptz[])
			AS v(discord_id, username, display_name, avatar, joined_at)
		WHERE a.discord_id = v.discord_id AND (
			(a.username, a.display_name, a.avatar) IS DISTINCT FROM (v.username, v.display_name, v.avatar)
			OR a.left_at IS NOT NULL OR a.joined_at IS NULL OR a.joined_at <> v.joined_at
		)
		""",
		(
			ids, [m["username"] for m in members], [m.get("display_name") for m in members],
			[m.get("avatar") for m in members], [m.get("joined_at") for m in members],
		),
	)
	cur.execute(
		"""
		UPDATE discord_accounts SET left_at = now(), updated_at = now()
		WHERE discord_id = ANY(%s) AND joined_at IS NOT NULL AND left_at IS NULL
		""",
		(left_ids,),
	)


def fetch_all_discord_ids(cur: Any) -> list[str]:
	"""今のテーブルと discord_accounts に出てくる、すべての Discord ID を返す。"""
	cur.execute(
		"""
		SELECT discord_id FROM discord_accounts
		UNION SELECT user_id FROM guild_members
		UNION SELECT discord_id FROM user_memberships
		UNION SELECT owner_discord_id FROM user_memberships WHERE owner_discord_id IS NOT NULL
		UNION SELECT discord_id FROM student_profiles
		UNION SELECT discord_id FROM paid_invitations
		UNION SELECT discord_id FROM users WHERE discord_id IS NOT NULL
		UNION SELECT discord_id FROM join_requests WHERE discord_id IS NOT NULL
		UNION SELECT user_id FROM role_member_assignments
		"""
	)
	return [row[0] for row in cur.fetchall()]
