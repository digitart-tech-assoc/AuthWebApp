"""役割: 管理画面の割当の保存に合わせて、会員種別（user_memberships）を更新する（#251）

会員種別のロール（member / sub_user / obog / pre_member）は user_memberships を正とし、
管理画面の割当の保存（PUT / PATCH /api/v1/manifest）を変更の入口とする。
割当の保存と同じトランザクションで、種別のロールの割当が実際に変わった人の、変わった種別の行だけを更新する。

- admin の行は保存では変更しない（admin ロールは Discord で直接付け外しし、sync で取り込む）
- 1 種別に複数のロールがある場合（MEMBER_ROLE_IDS など）、すべてを持つときだけその種別とし、一部だけ持つ状態にする保存は拒否する
- 2 つ以上の種別（member / sub垢 / OB/OG / pre-member）を持つ状態にする保存は拒否する（#368）
- sub垢 を新しく付ける保存は、本アカウント（持ち主）の指定がなければ拒否する（#364）

会員種別を変える経路（保存・/members/member/add・本会員化・pre_member の登録）は、トランザクションの最初に共通のロック（lock_memberships）を取る（#264・#276）。
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from app.core.config import SUB_ACCOUNT_LIMIT, MembershipType
from app.core.exceptions import MembershipAssignmentError
from app.core.membership_roles import membership_role_ids, missing_membership_role_id_env_vars
from app.db.audit_repository import (
	ACTION_UPDATE,
	SYSTEM_DB,
	TARGET_MEMBER_ROLES,
	TARGET_MEMBERSHIP,
	AuditContext,
	AuditLog,
	assignment_diff,
	insert_audit_logs,
)
from app.db.membership_history import SOURCE_ROLES_SAVE
from app.db.people_repository import has_active_payment, sync_people
from app.db.profile_role_repository import remove_grade_roles_from_obog

logger = logging.getLogger(__name__)

# 保存で更新する種別（admin は含めない）
SAVE_MANAGED_TYPES: tuple[str, ...] = (
	MembershipType.MEMBER,
	MembershipType.SUB_USER,
	MembershipType.OBOG,
	MembershipType.PRE_MEMBER,
)

# 同時に持つ状態にする保存を拒否する種別の組（すべての組。会員種別は 1 人 1 つ。#368）
EXCLUSIVE_TYPE_PAIRS: tuple[tuple[str, str], ...] = (
	(MembershipType.MEMBER, MembershipType.SUB_USER),
	(MembershipType.PRE_MEMBER, MembershipType.MEMBER),
	(MembershipType.PRE_MEMBER, MembershipType.SUB_USER),
	(MembershipType.MEMBER, MembershipType.OBOG),
	(MembershipType.PRE_MEMBER, MembershipType.OBOG),
	(MembershipType.OBOG, MembershipType.SUB_USER),
)


MEMBERSHIP_LOCK_KEY = "membership"


def save_managed_role_types() -> dict[str, str]:
	"""保存で種別を更新するロールの ID -> 種別 を返す（環境変数を呼び出しのたびに読む）。"""
	configured = membership_role_ids()
	return {role_id: m_type for m_type in SAVE_MANAGED_TYPES for role_id in configured[m_type]}


def lock_memberships(cur: Any) -> None:
	"""会員種別を変える全経路で共通のアドバイザリーロックを、呼び出し元のトランザクションで取る（#264）。

	同時に持てない種別の判定を、並行するほかの経路の変更が見えないまま通らないよう、種別の変更を全体で直列化する。
	デッドロックを避けるため、割当・種別の行に触れる前（トランザクションの最初の文）に取る。
	トランザクション単位のロックのため、コミット・ロールバックで外れる（Supabase の pooler のトランザクションモードでも使える）。
	同じトランザクションで取り直しても待たない。
	"""
	cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (MEMBERSHIP_LOCK_KEY,))


def fetch_membership_types_in_tx(cur: Any, discord_id: str) -> set[str]:
	"""user_memberships にある会員種別を、呼び出し元のトランザクションで読む。"""
	cur.execute("SELECT membership_type FROM user_memberships WHERE discord_id = %s", (discord_id,))
	return {row[0] for row in cur.fetchall()}


def is_eligible_owner(types: set[str]) -> bool:
	"""サブアカウントの持ち主になれる種別か（member か OB/OG で、サブアカウントではない）。"""
	return MembershipType.SUB_USER not in types and bool(types & {MembershipType.MEMBER, MembershipType.OBOG})


def fetch_sub_account_ids(cur: Any, owner_discord_id: str) -> list[str]:
	"""本アカウントに紐づくサブアカウントの Discord ID を、呼び出し元のトランザクションで読む。"""
	cur.execute(
		"SELECT discord_id FROM user_memberships WHERE owner_discord_id = %s ORDER BY discord_id", (owner_discord_id,)
	)
	return [row[0] for row in cur.fetchall()]


def is_former_account(cur: Any, discord_id: str) -> bool:
	"""別のアカウントに統合した、前のアカウントか（権限を付けない。#429）。"""
	cur.execute("SELECT 1 FROM discord_accounts WHERE discord_id = %s AND account_type = 'former'", (discord_id,))
	return cur.fetchone() is not None


def has_member_records(cur: Any, discord_id: str) -> bool:
	"""取り消していない支払いか学生プロフィールがあるか、統合した前のアカウントか（サブアカウントにしない。#364・#429）。"""
	if has_active_payment(cur, discord_id) or is_former_account(cur, discord_id):
		return True
	cur.execute("SELECT 1 FROM student_profiles WHERE discord_id = %s", (discord_id,))
	return cur.fetchone() is not None


def has_joined_type(cur: Any, discord_id: str, sub_user_role_ids: Iterable[str]) -> bool:
	"""member / sub_user / obog の行、または sub垢 ロールの割当があるか（呼び出し元のトランザクションで読む）。

	ある人は、pre_member として登録したり、本入会させたりしない（#276・#368）。
	"""
	cur.execute(
		"""
		SELECT 1 FROM user_memberships
		WHERE discord_id = %s AND membership_type IN ('member', 'sub_user', 'obog')
		LIMIT 1
		""",
		(discord_id,),
	)
	if cur.fetchone() is not None:
		return True
	sub_user_role_ids = list(sub_user_role_ids)
	if not sub_user_role_ids:
		return False
	cur.execute(
		"SELECT 1 FROM role_member_assignments WHERE user_id = %s AND role_id = ANY(%s)",
		(discord_id, sub_user_role_ids),
	)
	return cur.fetchone() is not None


def assignments_change_membership(role_ids: Iterable[str]) -> bool:
	"""保存する割当のロールに、会員種別のロールが含まれるか（含まれるときだけ lock_memberships を取る）。"""
	managed = save_managed_role_types()
	return any(role_id in managed for role_id in role_ids)


def membership_audit_logs(
	discord_id: str, added: list[str], removed: list[str], removed_owner: str | None = None, added_owner: str | None = None,
) -> list[AuditLog]:
	"""1 人分の種別の追加・削除（実際に変わったもの）を監査ログにする。変更がなければ空。

	removed_owner は、削除した sub_user の行にあった本アカウントの Discord ID。before に残す（#343）。
	added_owner は、追加した sub_user の行に入れた本アカウントの Discord ID。after に残す（#345）。
	"""
	after = assignment_diff(added, removed)
	if after is None:
		return []
	if added_owner is not None:
		after = {**after, "owner_discord_id": added_owner}
	before = {"owner_discord_id": removed_owner} if removed_owner is not None else None
	return [AuditLog(SYSTEM_DB, TARGET_MEMBERSHIP, discord_id, ACTION_UPDATE, before, after)]


def _delete_membership(cur: Any, discord_id: str, m_type: str) -> tuple[bool, str | None]:
	"""種別の行を削除し、(削除したか, 行にあった本アカウントの Discord ID) を返す。"""
	cur.execute(
		"DELETE FROM user_memberships WHERE discord_id = %s AND membership_type = %s RETURNING owner_discord_id",
		(discord_id, m_type),
	)
	row = cur.fetchone()
	return row is not None, row[0] if row is not None else None


def _remove_orphan_sub_accounts(cur: Any, owner_ids: Iterable[str]) -> tuple[list[str], list[AuditLog]]:
	"""member でも OB/OG でもなくなった本アカウントのサブアカウントを外す（#343）。

	sub_user の行（本アカウントとの対応を含む）と sub垢 ロールの割当を削除し、(外した Discord ID, 監査ログ) を返す。
	対応のないサブアカウント（手作業で付けたもの）は対象にならない。Discord のロールは次の push で外れる。
	member・OB/OG かどうかは、行とロールの割当のどちらかがあるかで判断する（行のない割当が残っていることがあるため）。
	member・OB/OG・sub垢 のロール ID のどれかが未設定なら、退会かどうかの判定や割当の削除ができないため、外さずに警告する。
	"""
	role_ids = membership_role_ids()
	sub_role_ids = sorted(role_ids[MembershipType.SUB_USER])
	owner_role_ids = {*role_ids[MembershipType.MEMBER], *role_ids[MembershipType.OBOG]}
	missing = missing_membership_role_id_env_vars((MembershipType.MEMBER, MembershipType.OBOG, MembershipType.SUB_USER))
	removed_ids: list[str] = []
	logs: list[AuditLog] = []
	for owner_id in sorted(owner_ids):
		if fetch_membership_types_in_tx(cur, owner_id) & {MembershipType.MEMBER, MembershipType.OBOG}:
			continue
		cur.execute("SELECT role_id FROM role_member_assignments WHERE user_id = %s", (owner_id,))
		if {row[0] for row in cur.fetchall()} & owner_role_ids:
			continue
		sub_ids = fetch_sub_account_ids(cur, owner_id)
		if sub_ids and missing:
			logger.warning(
				"Sub accounts are not removed because role IDs are not set: %s (owner_discord_id=%s, count=%d)",
				", ".join(missing), owner_id, len(sub_ids),
			)
			continue
		for sub_id in sub_ids:
			_delete_membership(cur, sub_id, MembershipType.SUB_USER)
			removed_ids.append(sub_id)
			logs.extend(membership_audit_logs(sub_id, [], [MembershipType.SUB_USER], owner_id))
			removed_role_ids = []
			for role_id in sub_role_ids:
				cur.execute("DELETE FROM role_member_assignments WHERE role_id = %s AND user_id = %s", (role_id, sub_id))
				if cur.rowcount > 0:
					removed_role_ids.append(role_id)
			if removed_role_ids:
				logs.append(AuditLog(
					SYSTEM_DB, TARGET_MEMBER_ROLES, sub_id, ACTION_UPDATE, None, assignment_diff([], removed_role_ids),
				))
	return removed_ids, logs


def _insert_sub_account(cur: Any, discord_id: str, owner_id: str | None, assigned_by: str | None) -> str:
	"""sub_user の行を持ち主つきで追加し、持ち主の Discord ID を返す（#364）。

	持ち主の種別と上限は、同じ保存でほかの人の種別も変わるため、全員分を更新した後に _check_owners で確認する。
	"""
	error = MembershipAssignmentError
	if not owner_id:
		raise error(error.OWNER_REQUIRED, discord_id, (MembershipType.SUB_USER,))
	if owner_id == discord_id:
		raise error(error.OWNER_NOT_ELIGIBLE, discord_id, (MembershipType.SUB_USER,))
	if has_member_records(cur, discord_id):
		raise error(error.HAS_MEMBER_RECORDS, discord_id, (MembershipType.SUB_USER,))
	cur.execute(
		"""
		INSERT INTO user_memberships (discord_id, membership_type, assigned_by, owner_discord_id, assigned_at, created_at)
		VALUES (%s, 'sub_user', %s, %s, now(), now())
		""",
		(discord_id, assigned_by, owner_id),
	)
	return owner_id


def _check_owners(cur: Any, new_owners: dict[str, str]) -> None:
	"""新しく付けたサブアカウントの持ち主が、保存後の状態で条件を満たすかを確認する（#364）。"""
	for sub_id, owner_id in sorted(new_owners.items()):
		if not is_eligible_owner(fetch_membership_types_in_tx(cur, owner_id)):
			raise MembershipAssignmentError(
				MembershipAssignmentError.OWNER_NOT_ELIGIBLE, sub_id, (MembershipType.SUB_USER,),
			)
		if len(fetch_sub_account_ids(cur, owner_id)) > SUB_ACCOUNT_LIMIT:
			raise MembershipAssignmentError(
				MembershipAssignmentError.OWNER_LIMIT_REACHED, sub_id, (MembershipType.SUB_USER,),
			)


def apply_membership_changes(
	cur: Any,
	changes: dict[str, tuple[list[str], list[str]]],
	audit: AuditContext | None = None,
	sub_account_owners: dict[str, str] | None = None,
	*,
	unmanageable_role_ids: frozenset[str] = frozenset(),
	source: str = SOURCE_ROLES_SAVE,
) -> dict[str, tuple[list[str], list[str]]]:
	"""割当の変更（replace_role_assignments の戻り値）に合わせて、呼び出し元のトランザクションで user_memberships を更新する。

	member と OB/OG の両方を失った人がいれば、その人のサブアカウントも外す（#343）。
	sub_account_owners（サブアカウント -> 持ち主の Discord ID）は、sub_user の行を新しく作る人の分だけを使う（#364）。
	OB/OG になった人からは学年のロールも外す。unmanageable_role_ids（Bot が操作できないロール）は外さない（#418）。
	source は、memberships に残す経路（#368）。
	種別として成り立たない状態になる場合は MembershipAssignmentError を送出する（呼び出し元でロールバックする）。
	Discord ID -> (追加した種別, 削除した種別) を返す（実際に変わったものだけ）。
	"""
	role_types = save_managed_role_types()
	type_role_ids: dict[str, set[str]] = {m_type: set() for m_type in SAVE_MANAGED_TYPES}
	for role_id, m_type in role_types.items():
		type_role_ids[m_type].add(role_id)

	# Discord ID -> 割当が変わった種別
	changed_types: dict[str, set[str]] = {}
	for role_id, (added, removed) in changes.items():
		m_type = role_types.get(role_id)
		if m_type is None:
			continue
		for discord_id in (*added, *removed):
			changed_types.setdefault(discord_id, set()).add(m_type)

	result: dict[str, tuple[list[str], list[str]]] = {}
	logs: list[AuditLog] = []
	# member か OB/OG のロールの割当を失った人（行がなかった人も含む）
	former_members: list[str] = []
	# 新しく付けたサブアカウント -> 持ち主
	new_owners: dict[str, str] = {}
	assigned_by = audit.actor_discord_id if audit is not None else None
	# 種別を変える経路同士を直列化する（並行すると、互いの変更が見えずに排他の判定を通るため）。
	# 呼び出し元がトランザクションの最初に取っている（#264）。取り直しは待たないため、取り忘れたときの保険として残す
	if changed_types:
		lock_memberships(cur)
	for discord_id in sorted(changed_types):
		types = changed_types[discord_id]
		cur.execute("SELECT role_id FROM role_member_assignments WHERE user_id = %s", (discord_id,))
		held = {row[0] for row in cur.fetchall()}
		held_counts = {m_type: len(ids & held) for m_type, ids in type_role_ids.items()}
		rows = fetch_membership_types_in_tx(cur, discord_id)
		# 種別を持つか: 割当が変わった種別は保存後の割当で、変わっていない種別は割当または行で判断する
		# （行だけあり割当がない人に、同時に持てない種別を付けさせないため）
		has_type = {
			m_type: held_counts[m_type] > 0 or (m_type not in types and m_type in rows)
			for m_type in SAVE_MANAGED_TYPES
		}

		for m_type in sorted(types):
			if 0 < held_counts[m_type] < len(type_role_ids[m_type]):
				raise MembershipAssignmentError(MembershipAssignmentError.PARTIAL, discord_id, (m_type,))
		if any(held_counts[m_type] > 0 for m_type in types) and is_former_account(cur, discord_id):
			raise MembershipAssignmentError(MembershipAssignmentError.FORMER_ACCOUNT, discord_id, tuple(sorted(types)))
		for first, second in EXCLUSIVE_TYPE_PAIRS:
			if (first in types or second in types) and has_type[first] and has_type[second]:
				raise MembershipAssignmentError(MembershipAssignmentError.EXCLUSIVE, discord_id, (first, second))

		added_types: list[str] = []
		removed_types: list[str] = []
		removed_owner: str | None = None
		for m_type in sorted(types):
			if held_counts[m_type] > 0 and m_type == MembershipType.SUB_USER and m_type not in rows:
				new_owners[discord_id] = _insert_sub_account(
					cur, discord_id, (sub_account_owners or {}).get(discord_id), assigned_by,
				)
				added_types.append(m_type)
			elif held_counts[m_type] > 0:
				cur.execute(
					"""
					INSERT INTO user_memberships (discord_id, membership_type, assigned_by, assigned_at, created_at)
					VALUES (%s, %s, %s, now(), now())
					ON CONFLICT (discord_id, membership_type) DO NOTHING
					""",
					(discord_id, m_type, assigned_by),
				)
				if cur.rowcount > 0:
					added_types.append(m_type)
			else:
				deleted, owner = _delete_membership(cur, discord_id, m_type)
				if deleted:
					removed_types.append(m_type)
					removed_owner = owner or removed_owner
		if any(m_type in types and held_counts[m_type] == 0 for m_type in (MembershipType.MEMBER, MembershipType.OBOG)):
			former_members.append(discord_id)
		if added_types or removed_types:
			result[discord_id] = (added_types, removed_types)
			logs.extend(membership_audit_logs(
				discord_id, added_types, removed_types, removed_owner, new_owners.get(discord_id),
			))

	_check_owners(cur, new_owners)
	orphan_ids, orphan_logs = _remove_orphan_sub_accounts(cur, former_members)
	for sub_id in orphan_ids:
		added_types, removed_types = result.get(sub_id, ([], []))
		result[sub_id] = (added_types, [*removed_types, MembershipType.SUB_USER])

	insert_audit_logs(cur, audit, [*logs, *orphan_logs])
	lost_ids = [discord_id for discord_id, (_, removed) in result.items() if removed]
	sync_people(cur, result, lost_ids=lost_ids, source=source)
	# OB/OG になった人から学年のロールを外す（Discord には次の push で反映する。#352）
	remove_grade_roles_from_obog(cur, result, audit, unmanageable_role_ids)
	return result
