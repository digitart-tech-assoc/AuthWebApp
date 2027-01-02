"""役割: 会員種別と admin 以外のロールの割当（role_assignments）と、そこから求める全員分の割当（#369）

読み取りを切り替えるまで、role_member_assignments を正とする。割当を変える処理は、同じトランザクションの最後に
mirror_assignments を呼び、変えた分を role_assignments に写す。会員種別と admin のロールは写さず、memberships などから計算する。
行は、変えた内容ではなく今の状態から決める。同じ範囲に何度呼んでも、結果は変わらない。
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.core.config import MembershipType
from app.core.membership_roles import membership_role_ids

# アカウントごとの、今の会員種別（admin を除く）。ビュー account_app_roles と同じ規則だが、admin の人の種別も返す
_ACCOUNT_TYPES = """
	SELECT a.discord_id, CASE WHEN a.account_type = 'sub' THEN 'sub_user' ELSE m.status END
	FROM discord_accounts a
	JOIN memberships m ON m.person_id = a.person_id AND m.ended_at IS NULL AND (m.expires_at IS NULL OR m.expires_at > now())
	WHERE a.account_type = 'main' OR (a.account_type = 'sub' AND m.status IN ('member', 'obog'))
	UNION ALL
	SELECT discord_id, 'admin' FROM discord_accounts
	WHERE is_admin AND account_type <> 'former' AND joined_at IS NOT NULL AND left_at IS NULL
"""


def _computed_role_ids() -> list[str]:
	"""role_assignments に入れないロール（会員種別と admin）"""
	return sorted({role_id for role_ids in membership_role_ids().values() for role_id in role_ids})


def mirror_assignments(
	cur: Any, *, role_ids: Iterable[str] | None = None, discord_ids: Iterable[str] | None = None,
) -> tuple[int, int]:
	"""呼び出し元のトランザクションで、role_member_assignments の内容を role_assignments に写し、(追加, 削除) の行数を返す。

	role_ids・discord_ids を渡すと、両方に当てはまる割当だけを対象にする（渡さなければ、すべて）。
	role_manifests にないロールの割当は写さない（ロールを消すと、割当も消えるため）。
	"""
	params = {
		"roles": None if role_ids is None else sorted(set(role_ids)),
		"users": None if discord_ids is None else sorted(set(discord_ids)),
		"computed": _computed_role_ids(),
	}
	if params["roles"] == [] or params["users"] == []:
		return 0, 0
	source = """
		SELECT o.role_id, o.user_id FROM role_member_assignments o JOIN role_manifests r ON r.role_id = o.role_id
		WHERE o.role_id <> ALL(%(computed)s)
			AND (%(roles)s::text[] IS NULL OR o.role_id = ANY(%(roles)s)) AND (%(users)s::text[] IS NULL OR o.user_id = ANY(%(users)s))
	"""
	cur.execute(
		f"""
		DELETE FROM role_assignments n
		WHERE (%(roles)s::text[] IS NULL OR n.role_id = ANY(%(roles)s)) AND (%(users)s::text[] IS NULL OR n.discord_id = ANY(%(users)s))
			AND NOT EXISTS (SELECT 1 FROM ({source}) s WHERE s.role_id = n.role_id AND s.user_id = n.discord_id)
		""",
		params,
	)
	removed = cur.rowcount
	# アカウントの行がない人（参加の通知を受け取れず、同期もまだの人など）にも割り当てられるよう、先に行を作る
	cur.execute(
		f"""
		INSERT INTO discord_accounts (discord_id) SELECT DISTINCT s.user_id FROM ({source}) s ORDER BY 1
		ON CONFLICT (discord_id) DO NOTHING
		""",
		params,
	)
	cur.execute(
		f"""
		INSERT INTO role_assignments (role_id, discord_id) SELECT s.role_id, s.user_id FROM ({source}) s ORDER BY 1, 2
		ON CONFLICT (role_id, discord_id) DO NOTHING
		""",
		params,
	)
	return cur.rowcount, removed


def fetch_computed_assignments(cur: Any, discord_id: str | None = None) -> dict[str, set[str]]:
	"""role_assignments と、会員種別・admin から計算したロールを合わせて、role_id -> Discord ID の集合で返す。

	discord_id を渡すと、その人の分だけを返す。
	"""
	cur.execute("SELECT role_id, discord_id FROM role_assignments WHERE %s::text IS NULL OR discord_id = %s", (discord_id, discord_id))
	result: dict[str, set[str]] = {}
	for role_id, user_id in cur.fetchall():
		result.setdefault(role_id, set()).add(user_id)
	configured = membership_role_ids()
	cur.execute(
		f"SELECT * FROM ({_ACCOUNT_TYPES}) AS t(discord_id, type) WHERE %s::text IS NULL OR discord_id = %s", (discord_id, discord_id),
	)
	for user_id, m_type in cur.fetchall():
		for role_id in configured[m_type]:
			result.setdefault(role_id, set()).add(user_id)
	return result


def compare_assignments(cur: Any) -> tuple[dict[str, tuple[list[str], list[str]]], list[str]]:
	"""今の割当と、新しい割当を比べる。role_id -> (新しいほうで増える人, 減る人) と、期限切れの仮会員を返す。

	role_manifests にないロールは、push の対象にならないため除く。
	"""
	cur.execute("SELECT o.role_id, o.user_id FROM role_member_assignments o JOIN role_manifests r ON r.role_id = o.role_id")
	old: dict[str, set[str]] = {}
	for role_id, user_id in cur.fetchall():
		old.setdefault(role_id, set()).add(user_id)
	cur.execute("SELECT role_id FROM role_manifests")
	known = {row[0] for row in cur.fetchall()}
	new = {role_id: users for role_id, users in fetch_computed_assignments(cur).items() if role_id in known}
	cur.execute(
		"""
		SELECT a.discord_id FROM discord_accounts a JOIN memberships m ON m.person_id = a.person_id
		WHERE a.account_type = 'main' AND m.status = 'pre_member' AND m.ended_at IS NULL AND m.expires_at <= now()
		ORDER BY a.discord_id
		"""
	)
	expired = [row[0] for row in cur.fetchall()]
	pre_member_role_ids = membership_role_ids()[MembershipType.PRE_MEMBER]
	differences = {}
	for role_id in sorted(old.keys() | new.keys()):
		added = new.get(role_id, set()) - old.get(role_id, set())
		removed = old.get(role_id, set()) - new.get(role_id, set())
		if role_id in pre_member_role_ids:
			removed -= set(expired)
		if added or removed:
			differences[role_id] = (sorted(added), sorted(removed))
	return differences, expired
