"""役割: 学生プロフィールの内容に合わせた、ロールの割当（role_member_assignments）の更新（#351・#352）"""

from __future__ import annotations

from typing import Any, Iterable

from app.core.config import MembershipType
from app.core.profile_roles import (
	DEPARTMENT_CATEGORY_NAME,
	DEPARTMENT_ROLE_NAMES,
	ResolvedRoles,
	RolePlan,
	department_role_plan,
	grade_role_plan,
	resolve_roles,
)
from app.db.audit_repository import AuditContext, insert_audit_logs
from app.db.guild_repository import member_roles_audit_logs


def _fetch_category_roles(cur: Any, category: str) -> list[tuple[str, str]]:
	cur.execute(
		"""
		SELECT r.role_id, r.name
		FROM role_manifests r JOIN role_categories c ON c.id = r.category_id
		WHERE c.name = %s
		ORDER BY r.role_id
		""",
		(category,),
	)
	return cur.fetchall()


def fetch_department_roles(cur: Any) -> ResolvedRoles:
	"""学部学科の対応にあるロール名を、「学部学科」カテゴリのロールから引く。"""
	return resolve_roles(
		DEPARTMENT_CATEGORY_NAME, DEPARTMENT_ROLE_NAMES.values(), _fetch_category_roles(cur, DEPARTMENT_CATEGORY_NAME),
	)


def apply_role_plans(
	cur: Any, discord_id: str, plans: Iterable[RolePlan], audit: AuditContext | None,
) -> tuple[list[str], list[str]]:
	"""1 人分の割当を、呼び出し元のトランザクションで plans に合わせる。(実際に追加したロール, 実際に外したロール) を返す。"""
	added: list[str] = []
	removed: list[str] = []
	for plan in plans:
		for role_id in sorted(plan.managed - plan.desired):
			cur.execute(
				"DELETE FROM role_member_assignments WHERE role_id = %s AND user_id = %s", (role_id, discord_id),
			)
			if cur.rowcount > 0:
				removed.append(role_id)
		for role_id in sorted(plan.desired):
			cur.execute(
				"INSERT INTO role_member_assignments (role_id, user_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
				(role_id, discord_id),
			)
			if cur.rowcount > 0:
				added.append(role_id)
	insert_audit_logs(cur, audit, member_roles_audit_logs(discord_id, added, removed))
	return added, removed


def is_obog(cur: Any, discord_id: str) -> bool:
	"""OB/OG か（obog の行があり、member の行がないか）を、呼び出し元のトランザクションで読む。"""
	cur.execute("SELECT membership_type FROM user_memberships WHERE discord_id = %s", (discord_id,))
	types = {row[0] for row in cur.fetchall()}
	return MembershipType.OBOG in types and MembershipType.MEMBER not in types


def remove_grade_roles_from_obog(cur: Any, discord_ids: Iterable[str], audit: AuditContext | None) -> None:
	"""discord_ids のうち OB/OG の人から、学年のロールの割当を外す（#352）。"""
	plan = grade_role_plan("", None, is_obog=True)
	if plan is None:
		return
	for discord_id in sorted(discord_ids):
		if is_obog(cur, discord_id):
			apply_role_plans(cur, discord_id, [plan], audit)


def fetch_profile_role_plans(cur: Any, department_roles: ResolvedRoles) -> list[tuple[str, list[RolePlan]]]:
	"""一括反映の対象（member / obog の行があり、sub_user の行がない人）の Discord ID と、付け外しするロールを返す。"""
	cur.execute(
		"""
		SELECT p.discord_id, p.department, p.student_number, p.grade, NOT EXISTS (
			SELECT 1 FROM user_memberships m WHERE m.discord_id = p.discord_id AND m.membership_type = 'member'
		)
		FROM student_profiles p
		WHERE EXISTS (
			SELECT 1 FROM user_memberships m
			WHERE m.discord_id = p.discord_id AND m.membership_type IN ('member', 'obog')
		) AND NOT EXISTS (
			SELECT 1 FROM user_memberships m WHERE m.discord_id = p.discord_id AND m.membership_type = 'sub_user'
		)
		ORDER BY p.discord_id
		"""
	)
	return [
		(discord_id, [
			plan for plan in (
				department_role_plan(department, department_roles),
				grade_role_plan(student_number, grade, is_obog=obog),
			) if plan is not None
		])
		for discord_id, department, student_number, grade, obog in cur.fetchall()
	]
