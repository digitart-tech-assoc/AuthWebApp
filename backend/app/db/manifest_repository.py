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
from app.core.role_order import position_at_bottom, sort_roles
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
ROLE_AUDIT_FIELDS = ("name", "color", "hoist", "mentionable", "permissions", "position", "category_id", "is_our_bot", "is_locked")


def fetch_manifest() -> dict[str, list[dict[str, Any]]]:
    """カテゴリを表示順に、ロールを全体の並び順（sort_roles）に並べて返す。"""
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
                SELECT role_id, name, color, hoist, mentionable, permissions, position, category_id, is_our_bot, is_locked
                FROM role_manifests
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
                    "is_locked": row[9],
                }
                for row in cur.fetchall()
            ]
    return {"categories": categories, "roles": sort_roles(categories, roles)}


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
	"""ロールを追加・更新する。is_locked は変えない（Discord に合わせて update_locked_roles が更新する）。"""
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


def _delete_assignments_of(cur: Any, role_ids: list[str]) -> dict[str, tuple[list[str], list[str]]]:
	"""削除したロールの割当を消し、監査ログ用の変更（role_id -> ([], 外れた人)）を返す（#369）。

	role_assignments の行は、ロールの削除に連動して消える。
	"""
	if not role_ids:
		return {}
	cur.execute("DELETE FROM role_member_assignments WHERE role_id = ANY(%s) RETURNING role_id, user_id", (role_ids,))
	removed: dict[str, list[str]] = {}
	for role_id, user_id in sorted(cur.fetchall()):
		removed.setdefault(role_id, []).append(user_id)
	return {role_id: ([], user_ids) for role_id, user_ids in removed.items()}


def _replace_manifest_rows(
	cur: Any, categories: list[dict[str, Any]], roles: list[dict[str, Any]],
) -> dict[str, tuple[list[str], list[str]]]:
	"""マニフェストを送られた内容に置き換える。送られなかった行は削除し、それ以外は UPSERT する。

	削除したロールの割当の変更（_delete_assignments_of の戻り値）を返す。
	"""
	cur.execute(
		"DELETE FROM role_manifests WHERE role_id <> ALL(%s) RETURNING role_id",
		([r["role_id"] for r in roles],),
	)
	deleted_assignments = _delete_assignments_of(cur, [row[0] for row in cur.fetchall()])
	cur.execute(
		"DELETE FROM role_categories WHERE id <> ALL(%s)",
		([c["id"] for c in categories],),
	)
	_upsert_categories(cur, categories)
	_upsert_roles(cur, roles)
	return deleted_assignments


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
	sub_account_owners: dict[str, str] | None = None,
) -> None:
	"""PUT /api/v1/manifest の保存。マニフェストと割り当てを1つのトランザクションで置き換える。

	会員種別のロールの割当が変わった人の user_memberships も同じトランザクションで更新する（apply_membership_changes）。
	種別として成り立たない割当なら MembershipAssignmentError を送出し、すべてロールバックする。
	sub垢 を新しく付ける人の持ち主は sub_account_owners（サブアカウント -> 持ち主の Discord ID）で渡す（#364）。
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
			deleted_assignments = _replace_manifest_rows(cur, categories, roles)
			changes = replace_role_assignments(cur, role_assignments)
			_reject_protected_assignment_changes(changes, protected_role_ids)
			# 会員種別のロールの割当が変わった人の user_memberships を同じトランザクションで更新する（#251）
			apply_membership_changes(
				cur, changes, audit, sub_account_owners, unmanageable_role_ids=protected_role_ids,
			)
			if audit is not None:
				insert_audit_logs(cur, audit, [
					*_row_audit_logs(TARGET_CATEGORY, CATEGORY_AUDIT_FIELDS, before_categories, _snapshot_categories(cur, None, lock=False)),
					*_row_audit_logs(TARGET_ROLE, ROLE_AUDIT_FIELDS, before_roles, _snapshot_roles(cur, None, lock=False)),
					*role_assignment_audit_logs({**deleted_assignments, **changes}),
				])
		conn.commit()


def update_role_id(old_id: str, new_id: str, audit: AuditContext | None = None) -> None:
	"""PushでDiscord側に作成されたロールの、DB上のID（仮ID、またはDiscordで削除された古いID）を正規のDiscord IDに更新する。

	audit を渡すと、置き換えを1行（割り当ての置き換えも含む）で記録する。記録に失敗したら置き換えも失敗させる。
	"""
	with _connect() as conn:
		with conn.cursor() as cur:
			# role_assignments の ID は、外部キーで一緒に変わる（#369）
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
	sub_account_owners: dict[str, str] | None = None,
) -> None:
	"""差分更新（PATCH）を使ってマニフェストを更新する

	割当は role_assignment_changes（role_id -> {"added": [...], "removed": [...]}）で指定されたメンバーだけを追加・削除し、
	指定されていないメンバーの割当には触れない（#228）。
	同じメンバーを added と removed の両方に指定した場合は RoleAssignmentChangeConflictError を送出し、すべてロールバックする。
	会員種別のロールの割当が変わった人の user_memberships も同じトランザクションで更新する（apply_membership_changes）。
	種別として成り立たない割当なら MembershipAssignmentError を送出し、すべてロールバックする。
	sub垢 を新しく付ける人の持ち主は sub_account_owners（サブアカウント -> 持ち主の Discord ID）で渡す（#364）。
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

			# 1. 削除処理（ロールの割当も消し、監査ログに残す。#369）
			if delete_role_ids:
				cur.execute("DELETE FROM role_manifests WHERE role_id = ANY(%s)", (delete_role_ids,))
			deleted_assignments = _delete_assignments_of(cur, delete_role_ids)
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
			apply_membership_changes(
				cur, changes, audit, sub_account_owners, unmanageable_role_ids=protected_role_ids,
			)

			if audit is not None:
				after_categories = _snapshot_categories(cur, category_ids, lock=False)
				after_roles = _snapshot_roles(cur, sorted(set(role_ids) | set(before_roles)), lock=False)
				insert_audit_logs(cur, audit, [
					*_row_audit_logs(TARGET_CATEGORY, CATEGORY_AUDIT_FIELDS, before_categories, after_categories),
					*_row_audit_logs(TARGET_ROLE, ROLE_AUDIT_FIELDS, before_roles, after_roles),
					*role_assignment_audit_logs({**deleted_assignments, **changes}),
				])
		conn.commit()


class RoleNameConflictError(Exception):
	"""同じ名前のロールがすでにある。"""


def normalize_role_name(name: str) -> str:
	"""ロール名の重複判定に使う形にする（前後の空白と大文字・小文字の違いを無視する）。"""
	return name.strip().casefold()


def _locked_role_changes(
	roles: dict[str, dict[str, Any]], discord_positions: dict[str, int], bot_position: int,
) -> dict[str, tuple[bool, int]]:
	"""Discord の並びに合わせるために変える (is_locked, position) を、ロール ID ごとに返す。

	- Bot の最上位ロール以上のロール: Bot が動かせないため、Discord での順序に合わせる。順序が同じなら position は変えない
	- Bot より下になったロール: 属するカテゴリの末尾に入れる
	Discord にないロールは変えない。
	"""
	locked = [rid for rid in roles if discord_positions.get(rid, -1) >= bot_position]
	in_db_order = sorted(locked, key=lambda rid: (-roles[rid]["position"], str(roles[rid]["name"]), rid))
	in_discord_order = sorted(locked, key=lambda rid: -discord_positions[rid])
	keeps_order = in_db_order == in_discord_order and all(roles[rid]["is_locked"] for rid in locked)
	after = {
		rid: (True, roles[rid]["position"] if keeps_order else discord_positions[rid]) for rid in locked
	}
	current = {rid: {**row, "is_locked": True} if rid in after else dict(row) for rid, row in roles.items()}
	unlocked = [rid for rid, row in roles.items() if row["is_locked"] and rid in discord_positions and rid not in after]
	for rid in sorted(unlocked, key=lambda rid: -roles[rid]["position"]):
		current[rid]["position"] = position_at_bottom(current.values(), current[rid]["category_id"])
		current[rid]["is_locked"] = False
		after[rid] = (False, current[rid]["position"])
	return {rid: v for rid, v in after.items() if v != (roles[rid]["is_locked"], roles[rid]["position"])}


@retry_on_deadlock
def update_locked_roles(
	discord_positions: dict[str, int], bot_position: int, audit: AuditContext | None = None,
) -> None:
	"""Bot の最上位ロール以上のロール（is_locked）を、Discord の今の並びに合わせて更新する（#327）。

	discord_positions は Discord のロール ID -> position、bot_position は Bot の最上位ロールの position。
	変わった行だけを更新し、同じトランザクションで監査ログに記録する。
	デッドロックで失敗した場合は、1 回だけ呼び直す（retry_on_deadlock。#264）。
	"""
	with _connect() as conn:
		with conn.cursor() as cur:
			before = _snapshot_roles(cur, None, lock=True)
			changes = _locked_role_changes(before, discord_positions, bot_position)
			for role_id, (is_locked, position) in sorted(changes.items()):
				cur.execute(
					"UPDATE role_manifests SET is_locked = %s, position = %s, updated_at = now() WHERE role_id = %s",
					(is_locked, position, role_id),
				)
			if changes:
				insert_audit_logs(cur, audit, _row_audit_logs(
					TARGET_ROLE, ROLE_AUDIT_FIELDS, before, _snapshot_roles(cur, None, lock=False),
				))
		conn.commit()


def insert_member_created_role(
	role: dict[str, Any], audit: AuditContext | None = None
) -> tuple[dict[str, Any], list[str]]:
	"""member が作成したロールを、Discord で作成済みの実 ID でマニフェストに追加する。

	同名ロールとロール数の確認から追加までを、member によるロール作成同士で直列化する。
	選んだカテゴリの末尾に入れる。既存のロールの position は変えない（#327）。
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
			rows = [{"role_id": role_id, **r} for role_id, r in existing.items()]
			row = {**role, "position": position_at_bottom(rows, role["category_id"])}
			categories = [{"id": cid, **c} for cid, c in _snapshot_categories(cur, None, lock=False).items()]
			ordered_ids = [r["role_id"] for r in sort_roles(categories, [*rows, row])]
			above_ids = ordered_ids[:ordered_ids.index(role["role_id"])]

			_upsert_roles(cur, [row])
			insert_audit_logs(cur, audit, _row_audit_logs(
				TARGET_ROLE, ROLE_AUDIT_FIELDS, existing, _snapshot_roles(cur, None, lock=False),
			))
		conn.commit()
	return row, above_ids[::-1]
