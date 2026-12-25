"""役割: 学生プロフィールの内容に合わせた、ロールの割当（role_member_assignments）の更新（#351）"""

from __future__ import annotations

from typing import Any, Iterable

from app.core.profile_roles import RolePlan, department_role_plan
from app.db.audit_repository import AuditContext, insert_audit_logs
from app.db.guild_repository import member_roles_audit_logs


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


def fetch_profile_role_plans(cur: Any) -> list[tuple[str, list[RolePlan]]]:
	"""一括反映の対象（member / obog の行があり、sub_user の行がない人）の Discord ID と、付け外しするロールを返す。"""
	cur.execute(
		"""
		SELECT p.discord_id, p.department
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
		(discord_id, [plan for plan in (department_role_plan(department),) if plan is not None])
		for discord_id, department in cur.fetchall()
	]
