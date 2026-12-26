"""役割: ロールマニフェストおよびロールカテゴリに関する永続化処理"""

from __future__ import annotations

from typing import Any

from app.db.audit_repository import (
	ACTION_CREATE,
	ACTION_DELETE,
	ACTION_RENAME_ID,
	ACTION_UPDATE,
	SYSTEM_DB,
	TARGET_CATEGORY,
	TARGET_ROLE,
	AuditContext,
	AuditLog,
	diff_fields,
	insert_audit_logs,
)
from app.core.config import DISCORD_GUILD_ROLE_LIMIT, ROLE_SELF_CREATE_TOTAL_LIMIT
from app.core.exceptions import ProtectedRoleAssignmentError, RoleLimitExceededError
from app.db.connection import _connect, retry_on_deadlock
from app.db.guild_repository import apply_role_assignment_changes, replace_role_assignments, role_assignment_audit_logs
from app.db.membership_assignment_repository import (
	apply_membership_changes,
	assignments_change_membership,
	lock_memberships,
)

# 監査ログで比べるフィールド（updated_at・is_managed_by_app は含めない）
CATEGORY_AUDIT_FIELDS = ("name", "display_order", "is_collapsed", "permissions", "is_restricted")
ROLE_AUDIT_FIELDS = ("name", "color", "hoist", "mentionable", "permissions", "position", "category_id", "is_our_bot")


def fetch_manifest() -> dict[str, list[dict[str, Any]]]:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, display_order, is_collapsed, COALESCE(permissions, 0), COALESCE(is_restricted, FALSE)
                FROM role_categories
                ORDER BY display_order ASC, name ASC
                """
            )
            categories = [
                {
                    "id": row[0],
                    "name": row[1],
                    "display_order": row[2],
                    "is_collapsed": row[3],
                    "permissions": int(row[4]),
                    "is_restricted": bool(row[5]),
                }
                for row in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT role_id, name, color, hoist, mentionable, permissions, position, category_id, is_our_bot
                FROM role_manifests
                ORDER BY position DESC, name ASC
                """
            )
            roles = [
                {
                    "role_id": row[0],
                    "name": row[1],
                    "color": row[2],
                    "hoist": row[3],
                    "mentionable": row[4],
                    "permissions": int(row[5]),
                    "position": row[6],
                    "category_id": row[7],
                    "is_our_bot": bool(row[8]),
                }
                for row in cur.fetchall()
            ]
    return {"categories": categories, "roles": roles}


def _upsert_categories(cur: Any, categories: list[dict[str, Any]]) -> None:
	for c in categories:
		cur.execute(
			"""
			INSERT INTO role_categories (id, name, display_order, is_collapsed, permissions, is_restricted)
			VALUES (%s, %s, %s, %s, %s, %s)
			ON CONFLICT (id) DO UPDATE SET
				name = EXCLUDED.name,
				display_order = EXCLUDED.display_order,
				is_collapsed = EXCLUDED.is_collapsed,
				permissions = EXCLUDED.permissions,
				is_restricted = EXCLUDED.is_restricted
			""",
			(
				c["id"], c["name"], c.get("display_order", 0),
				c.get("is_collapsed", False), int(c.get("permissions", 0)),
				bool(c.get("is_restricted", False))
			),
		)


def _upsert_roles(cur: Any, roles: list[dict[str, Any]]) -> None:
	for r in roles:
		cur.execute(
			"""
			INSERT INTO role_manifests
			(role_id, name, color, hoist, mentionable, permissions, position, category_id, is_our_bot)
			VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
			ON CONFLICT (role_id) DO UPDATE SET
				name = EXCLUDED.name,
				color = EXCLUDED.color,
				hoist = EXCLUDED.hoist,
				mentionable = EXCLUDED.mentionable,
				permissions = EXCLUDED.permissions,
				position = EXCLUDED.position,
				category_id = EXCLUDED.category_id,
				is_our_bot = EXCLUDED.is_our_bot,
				updated_at = now()
			""",
			(
				r["role_id"], r["name"], r.get("color", "#000000"),
				r.get("hoist", False), r.get("mentionable", False),
				int(r.get("permissions", 0)), r["position"],
				r.get("category_id"), r.get("is_our_bot", False)
			),
		)


def _replace_manifest_rows(cur: Any, categories: list[dict[str, Any]], roles: list[dict[str, Any]]) -> None:
	"""マニフェストを送られた内容に置き換える。送られなかった行は削除し、それ以外は UPSERT する。"""
	cur.execute(
		"DELETE FROM role_manifests WHERE role_id <> ALL(%s)",
		([r["role_id"] for r in roles],),
	)
	cur.execute(
		"DELETE FROM role_categories WHERE id <> ALL(%s)",
		([c["id"] for c in categories],),
	)
	_upsert_categories(cur, categories)
	_upsert_roles(cur, roles)


def _count_roles(cur: Any) -> int:
	cur.execute("SELECT count(*) FROM role_manifests")
	row = cur.fetchone()
	return int(row[0]) if row else 0


def _snapshot_categories(cur: Any, ids: list[str] | None, *, lock: bool) -> dict[str, dict[str, Any]]:
	"""カテゴリの行を id -> 行 で読む。ids が None なら全件を読む。"""
	sql = "SELECT id, " + ", ".join(CATEGORY_AUDIT_FIELDS) + " FROM role_categories"
	params: tuple = ()
	if ids is not None:
		sql += " WHERE id = ANY(%s)"
		params = (ids,)
	if lock:
		sql += " FOR UPDATE"
	cur.execute(sql, params)
	return {row[0]: dict(zip(CATEGORY_AUDIT_FIELDS, row[1:])) for row in cur.fetchall()}


def _snapshot_roles(
	cur: Any,
	role_ids: list[str] | None,
	*,
	category_ids: list[str] | None = None,
	lock: bool,
) -> dict[str, dict[str, Any]]:
	"""ロールの行を role_id -> 行 で読む。role_ids が None なら全件を読む。

	category_ids を渡すと、そのカテゴリに属するロールも読む（カテゴリ削除の ON DELETE SET NULL で変わる行）。
	"""
	sql = "SELECT role_id, " + ", ".join(ROLE_AUDIT_FIELDS) + " FROM role_manifests"
	params: tuple = ()
	if role_ids is not None:
		sql += " WHERE role_id = ANY(%s) OR category_id = ANY(%s)"
		params = (role_ids, category_ids or [])
	if lock:
		sql += " FOR UPDATE"
	cur.execute(sql, params)
	return {row[0]: dict(zip(ROLE_AUDIT_FIELDS, row[1:])) for row in cur.fetchall()}


def _row_audit_logs(
	target_type: str,
	fields: tuple[str, ...],
	before_rows: dict[str, dict[str, Any]],
	after_rows: dict[str, dict[str, Any]],
) -> list[AuditLog]:
	"""変更前後の行を比べ、変わった行だけを監査ログにする（1対象1行）。"""
	logs: list[AuditLog] = []
	for target_id in sorted(set(before_rows) | set(after_rows)):
		before = before_rows.get(target_id)
		after = after_rows.get(target_id)
		diff = diff_fields(before, after, fields)
		if diff is None:
			continue
		action = ACTION_CREATE if before is None else ACTION_DELETE if after is None else ACTION_UPDATE
		logs.append(AuditLog(SYSTEM_DB, target_type, target_id, action, diff[0], diff[1]))
	return logs


def _reject_protected_assignment_changes(
	changes: dict[str, tuple[list[str], list[str]]],
	protected_role_ids: frozenset[str],
) -> None:
	"""Discord で直接付け外しするロールの割当が実際に変わる場合は ProtectedRoleAssignmentError を送出する（#251）。"""
	for role_id in sorted(protected_role_ids & set(changes)):
		added, removed = changes[role_id]
		if added or removed:
			raise ProtectedRoleAssignmentError(role_id)


def save_manifest(categories: list[dict[str, Any]], roles: list[dict[str, Any]]) -> None:
	with _connect() as conn:
		with conn.cursor() as cur:
			_replace_manifest_rows(cur, categories, roles)
		conn.commit()


@retry_on_deadlock
def replace_manifest(
	categories: list[dict[str, Any]],
	roles: list[dict[str, Any]],
	role_assignments: dict[str, list[str]],
	audit: AuditContext | None = None,
	protected_role_ids: frozenset[str] = frozenset(),
) -> None:
	"""PUT /api/v1/manifest の保存。マニフェストと割り当てを1つのトランザクションで置き換える。

	会員種別のロールの割当が変わった人の user_memberships も同じトランザクションで更新する（apply_membership_changes）。
	種別として成り立たない割当なら MembershipAssignmentError を送出し、すべてロールバックする。
	protected_role_ids（Discord で直接付け外しするロール）の割当が実際に変わる場合は ProtectedRoleAssignmentError を送出し、すべてロールバックする。
	ロール数が DISCORD_GUILD_ROLE_LIMIT を超える場合は、DB に触れずに RoleLimitExceededError を送出する（#235）。
	会員種別のロールの割当を送るときは、トランザクションの最初に lock_memberships を取る。
	デッドロックで失敗した場合は、1 回だけ呼び直す（retry_on_deadlock。#264）。

	audit を渡すと、変更前の全行と比べて実際に追加・更新・削除された行だけを同じトランザクションで記録する。
	"""
	if len({r["role_id"] for r in roles}) > DISCORD_GUILD_ROLE_LIMIT:
		raise RoleLimitExceededError(DISCORD_GUILD_ROLE_LIMIT)
	with _connect() as conn:
		with conn.cursor() as cur:
			# 会員種別を変えうる保存は、ほかの行に触れる前に共通のロックを取る（#264）
			if assignments_change_membership(role_assignments):
				lock_memberships(cur)
			if audit is not None:
				before_categories = _snapshot_categories(cur, None, lock=True)
				before_roles = _snapshot_roles(cur, None, lock=True)
			_replace_manifest_rows(cur, categories, roles)
			changes = replace_role_assignments(cur, role_assignments)
			_reject_protected_assignment_changes(changes, protected_role_ids)
			# 会員種別のロールの割当が変わった人の user_memberships を同じトランザクションで更新する（#251）
			apply_membership_changes(cur, changes, audit)
			if audit is not None:
				insert_audit_logs(cur, audit, [
					*_row_audit_logs(TARGET_CATEGORY, CATEGORY_AUDIT_FIELDS, before_categories, _snapshot_categories(cur, None, lock=False)),
					*_row_audit_logs(TARGET_ROLE, ROLE_AUDIT_FIELDS, before_roles, _snapshot_roles(cur, None, lock=False)),
					*role_assignment_audit_logs(changes),
				])
		conn.commit()


def update_role_id(old_id: str, new_id: str, audit: AuditContext | None = None) -> None:
	"""PushでDiscord側に作成されたロールの、DB上のID（仮ID、またはDiscordで削除された古いID）を正規のDiscord IDに更新する。

	audit を渡すと、置き換えを1行（割り当ての置き換えも含む）で記録する。記録に失敗したら置き換えも失敗させる。
	"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute("UPDATE role_manifests SET role_id = %s WHERE role_id = %s", (new_id, old_id))
			renamed = cur.rowcount > 0
			cur.execute("UPDATE role_member_assignments SET role_id = %s WHERE role_id = %s", (new_id, old_id))
			renamed = renamed or cur.rowcount > 0
			if renamed:
				insert_audit_logs(cur, audit, [
					AuditLog(SYSTEM_DB, TARGET_ROLE, new_id, ACTION_RENAME_ID, {"role_id": old_id}, {"role_id": new_id}),
				])
		conn.commit()


@retry_on_deadlock
def patch_manifest_db(
	upsert_categories: list[dict[str, Any]],
	delete_category_ids: list[str],
	upsert_roles: list[dict[str, Any]],
	delete_role_ids: list[str],
	role_assignment_changes: dict[str, dict[str, list[str]]],
	audit: AuditContext | None = None,
	protected_role_ids: frozenset[str] = frozenset(),
) -> None:
	"""差分更新（PATCH）を使ってマニフェストを更新する

	割当は role_assignment_changes（role_id -> {"added": [...], "removed": [...]}）で指定されたメンバーだけを追加・削除し、
	指定されていないメンバーの割当には触れない（#228）。
	同じメンバーを added と removed の両方に指定した場合は RoleAssignmentChangeConflictError を送出し、すべてロールバックする。
	会員種別のロールの割当が変わった人の user_memberships も同じトランザクションで更新する（apply_membership_changes）。
	種別として成り立たない割当なら MembershipAssignmentError を送出し、すべてロールバックする。
	protected_role_ids（Discord で直接付け外しするロール）の割当が実際に変わる場合は ProtectedRoleAssignmentError を送出し、すべてロールバックする。
	ロールを追加して、保存後のロール数が DISCORD_GUILD_ROLE_LIMIT を超える場合は RoleLimitExceededError を送出し、すべてロールバックする（#235）。
	件数は同じトランザクションの中で、削除・UPSERT の後に数える。保存前より減る（増えない）保存は、上限を超えていても拒否しない。
	会員種別のロールの割当を送るときは、トランザクションの最初に lock_memberships を取る。
	デッドロックで失敗した場合は、1 回だけ呼び直す（retry_on_deadlock。#264）。

	audit を渡すと、変更のあった行だけを同じトランザクションで記録する。記録に失敗したら変更も失敗させる。
	"""
	with _connect() as conn:
		with conn.cursor() as cur:
			# 会員種別を変えうる保存は、ほかの行に触れる前に共通のロックを取る（#264）
			if assignments_change_membership(role_assignment_changes):
				lock_memberships(cur)
			if audit is not None:
				# 削除するカテゴリに属するロールは ON DELETE SET NULL で category_id が変わるため、読む範囲に含める
				category_ids = sorted({c["id"] for c in upsert_categories} | set(delete_category_ids))
				role_ids = sorted({r["role_id"] for r in upsert_roles} | set(delete_role_ids))
				before_categories = _snapshot_categories(cur, category_ids, lock=True)
				before_roles = _snapshot_roles(cur, role_ids, category_ids=list(delete_category_ids), lock=True)

			roles_before = _count_roles(cur) if upsert_roles else 0

			# 1. 削除処理
			if delete_role_ids:
				cur.execute("DELETE FROM role_manifests WHERE role_id = ANY(%s)", (delete_role_ids,))
			if delete_category_ids:
				cur.execute("DELETE FROM role_categories WHERE id = ANY(%s)", (delete_category_ids,))

			# 2. カテゴリのUPSERT
			_upsert_categories(cur, upsert_categories)

			# 3. ロールのUPSERT
			_upsert_roles(cur, upsert_roles)
			if upsert_roles:
				# 保存後のロール数を、同じトランザクションの中で数える（#235）
				roles_after = _count_roles(cur)
				if roles_after > DISCORD_GUILD_ROLE_LIMIT and roles_after > roles_before:
					raise RoleLimitExceededError(DISCORD_GUILD_ROLE_LIMIT)

			# 4. メンバー割り当ての適用（指定されたメンバーだけを追加・削除する。#228）
			changes = apply_role_assignment_changes(cur, role_assignment_changes)
			_reject_protected_assignment_changes(changes, protected_role_ids)
			# 会員種別のロールの割当が変わった人の user_memberships を同じトランザクションで更新する（#251）
			apply_membership_changes(cur, changes, audit)

			if audit is not None:
				after_categories = _snapshot_categories(cur, category_ids, lock=False)
				after_roles = _snapshot_roles(cur, sorted(set(role_ids) | set(before_roles)), lock=False)
				insert_audit_logs(cur, audit, [
					*_row_audit_logs(TARGET_CATEGORY, CATEGORY_AUDIT_FIELDS, before_categories, after_categories),
					*_row_audit_logs(TARGET_ROLE, ROLE_AUDIT_FIELDS, before_roles, after_roles),
					*role_assignment_audit_logs(changes),
				])
		conn.commit()


class RoleNameConflictError(Exception):
	"""同じ名前のロールがすでにある。"""


def normalize_role_name(name: str) -> str:
	"""ロール名の重複判定に使う形にする（前後の空白と大文字・小文字の違いを無視する）。"""
	return name.strip().casefold()


def _new_role_index(
	ordered_roles: list[dict[str, Any]],
	categories: dict[str, dict[str, Any]],
	category_id: str,
	locked_role_ids: frozenset[str] | None,
) -> int:
	"""新規ロールを挿入する位置（上から並べたロール一覧での添字）を返す。

	規則は管理者画面の新規作成（frontend の rolePosition.ts の calcNewRoleInsertionIndex）と同じにする。
	- カテゴリにロールがあれば、その末尾のすぐ下
	- なければ、表示順で前にある、ロールのある直近のカテゴリの末尾のすぐ下
	- それもなければ、表示順で後ろにある、ロールのある直近のカテゴリの先頭のすぐ上
	- どのカテゴリにもロールがなければ、最下位
	いずれの場合も、locked_role_ids（Discord で Bot の最上位ロール以上の位置にあるロール）の中で一番下より、上にはしない。
	Discord にないロールは、上のほうに残っていても基準にしない。
	locked_role_ids が None（Discord から取得できない）なら、Bot の統合ロールより上にはしない。
	"""
	indexes_by_category: dict[str, list[int]] = {}
	for i, role in enumerate(ordered_roles):
		if role["category_id"] is not None:
			indexes_by_category.setdefault(role["category_id"], []).append(i)

	category_ids = sorted(categories, key=lambda cid: (categories[cid]["display_order"], categories[cid]["name"]))
	index = len(ordered_roles)
	if category_id in categories:
		selected = category_ids.index(category_id)
		upper = next((cid for cid in reversed(category_ids[:selected + 1]) if cid in indexes_by_category), None)
		lower = next((cid for cid in category_ids[selected + 1:] if cid in indexes_by_category), None)
		if upper is not None:
			index = indexes_by_category[upper][-1] + 1
		elif lower is not None:
			index = indexes_by_category[lower][0]

	if locked_role_ids is not None:
		below_locked = max((i + 1 for i, r in enumerate(ordered_roles) if r["role_id"] in locked_role_ids), default=0)
		return max(index, below_locked)
	bot_role = next((r for r in ordered_roles if r["is_our_bot"]), None) or next(
		(r for r in ordered_roles if str(r["name"]).lower() == "bot"), None
	)
	if bot_role is None:
		return index
	first_editable = next(
		(i for i, r in enumerate(ordered_roles) if r["position"] < bot_role["position"]), len(ordered_roles)
	)
	return max(index, first_editable)


def _update_role_positions(cur: Any, positions: dict[str, int]) -> None:
	if not positions:
		return
	cur.execute(
		"""
		UPDATE role_manifests AS r SET position = v.position, updated_at = now()
		FROM unnest(%s::text[], %s::int[]) AS v(role_id, position)
		WHERE r.role_id = v.role_id
		""",
		(list(positions.keys()), list(positions.values())),
	)


def insert_member_created_role(
	role: dict[str, Any], audit: AuditContext | None = None, *, locked_role_ids: frozenset[str] | None = None,
) -> tuple[dict[str, Any], list[str]]:
	"""member が作成したロールを、Discord で作成済みの実 ID でマニフェストに追加する。

	同名ロールとロール数の確認から追加までを、member によるロール作成同士で直列化する。
	選んだカテゴリの末尾に入れ（_new_role_index を参照）、それより上のロールの position を必要な分だけ上へずらす。
	既存ロール同士の順序は変えない。position が同じロールは、画面の表示順（名前順）のまま別の値に分ける。
	同じ名前のロールがあれば RoleNameConflictError を送出する。
	マニフェストのロール数が ROLE_SELF_CREATE_TOTAL_LIMIT 以上なら RoleLimitExceededError を送出する（#235）。
	追加した行と、それより上にあるロールの ID（近い順）を返す。
	"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("member-role-create",))
			existing = _snapshot_roles(cur, None, lock=True)
			name_key = normalize_role_name(role["name"])
			if any(normalize_role_name(str(r["name"])) == name_key for r in existing.values()):
				raise RoleNameConflictError(role["name"])
			if len(existing) >= ROLE_SELF_CREATE_TOTAL_LIMIT:
				raise RoleLimitExceededError(ROLE_SELF_CREATE_TOTAL_LIMIT)
			# 画面と同じく position の大きい順（同じなら名前順）に並べる（fetch_manifest を参照）
			ordered = sorted(
				({"role_id": role_id, **r} for role_id, r in existing.items()),
				key=lambda r: (-r["position"], r["name"], r["role_id"]),
			)
			index = _new_role_index(
				ordered, _snapshot_categories(cur, None, lock=False), role["category_id"], locked_role_ids,
			)
			above, below = ordered[:index], ordered[index:]

			# 下から順に、直下より大きい値を割り当てる。すでに大きければ変えない
			changed: dict[str, int] = {}
			last: int | None = None

			def assign_position(current: int) -> int:
				nonlocal last
				last = current if last is None else max(current, last + 1)
				return last

			for r in reversed(below):
				position = assign_position(r["position"])
				if position != r["position"]:
					changed[r["role_id"]] = position
			row = {**role, "position": assign_position(1)}
			for r in reversed(above):
				position = assign_position(r["position"])
				if position != r["position"]:
					changed[r["role_id"]] = position

			_update_role_positions(cur, changed)
			_upsert_roles(cur, [row])
			insert_audit_logs(cur, audit, _row_audit_logs(
				TARGET_ROLE, ROLE_AUDIT_FIELDS, existing, _snapshot_roles(cur, None, lock=False),
			))
		conn.commit()
	return row, [r["role_id"] for r in reversed(above)]
