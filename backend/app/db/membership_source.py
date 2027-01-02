"""役割: 会員種別とロールの割当を、今のテーブルと新しいテーブルのどちらから読むかの切り替え（#369）

環境変数 MEMBERSHIP_SOURCE で選ぶ。切り替えた後に問題があれば、値を戻して再起動すれば元に戻る（書き込みは、どちらでも両方に行う）。
- legacy（既定）: user_memberships と role_member_assignments
- memberships: memberships・discord_accounts・role_assignments

画面・API・Bot に返す値と、権限の判定に使う読み取りだけを切り替える。会員種別を変える処理の途中の確認は、切り替えない。
今のテーブルを変えた後、新しいテーブルに写す（sync_people）前に読むものがあり、変える前の状態を見てしまうため。
"""

from __future__ import annotations

import os

SOURCE_LEGACY = "legacy"
SOURCE_MEMBERSHIPS = "memberships"

# アカウントごとの、今の会員種別。列は user_memberships に合わせる（持ち主は除く）。
# ビュー account_app_roles と同じ規則だが、admin の人の会員種別も別の行で返す。サブアカウントと admin は、付けた日時を持たない
COMPUTED_TYPES_SQL = """
	SELECT a.discord_id, m.status AS membership_type, m.granted_by AS assigned_by,
		m.started_at AS assigned_at, m.started_at AS created_at
	FROM discord_accounts a JOIN memberships m ON m.person_id = a.person_id
	WHERE a.account_type = 'main' AND m.ended_at IS NULL AND (m.expires_at IS NULL OR m.expires_at > now())
	UNION ALL
	SELECT a.discord_id, 'sub_user', NULL, NULL, NULL
	FROM discord_accounts a JOIN memberships m ON m.person_id = a.person_id
	WHERE a.account_type = 'sub' AND m.status IN ('member', 'obog') AND m.ended_at IS NULL
	UNION ALL
	SELECT discord_id, 'admin', NULL, NULL, NULL FROM discord_accounts
	WHERE is_admin AND account_type <> 'former' AND joined_at IS NOT NULL AND left_at IS NULL
"""


def _source() -> str:
	return os.getenv("MEMBERSHIP_SOURCE", "").strip() or SOURCE_LEGACY


def validate_membership_source() -> None:
	"""知らない値なら起動を止める。書き間違いで、切り替えたつもりのまま古いほうを読み続けないようにするため。"""
	if _source() not in (SOURCE_LEGACY, SOURCE_MEMBERSHIPS):
		raise RuntimeError(f"MEMBERSHIP_SOURCE must be '{SOURCE_LEGACY}' or '{SOURCE_MEMBERSHIPS}'")


def uses_memberships() -> bool:
	"""新しいテーブルから読むか（環境変数を呼び出しのたびに読む）。"""
	return _source() == SOURCE_MEMBERSHIPS


def account_types_table(alias: str = "") -> str:
	"""会員種別を読む SQL の、FROM に書く表（別名も付ける）。列は discord_id・membership_type・assigned_by・assigned_at・created_at。"""
	if uses_memberships():
		return f"({COMPUTED_TYPES_SQL}) AS {alias or 'user_memberships'}"
	return f"user_memberships {alias}".strip()
