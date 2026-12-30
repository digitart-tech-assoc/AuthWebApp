"""役割: ユーザーメンバーシップに関する永続化処理"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.core.config import MEMBERSHIP_PRIORITY_SQL, MembershipType
from app.core.membership_roles import membership_role_ids
from app.db.audit_repository import AuditContext, insert_audit_logs
from app.db.connection import _connect, _log_db_access, retry_on_deadlock
from app.db.guild_repository import member_roles_audit_logs, replace_role_assignments, role_assignment_audit_logs
from app.db.membership_assignment_repository import (
	SAVE_MANAGED_TYPES,
	is_member_or_sub_user,
	lock_memberships,
	membership_audit_logs,
)

logger = logging.getLogger(__name__)


def is_prospective_form_open() -> bool:
	"""入学見込み仮入会フォームが受け付け可能な期間か判定（毎年2月1日～4月5日、日本時間）
	
	Returns:
		True: 受け付け可能期間内
		False: 受け付け不可期間
	"""
	# 日本時間（JST）で現在日付を取得
	jst_tz = timezone(timedelta(hours=9))
	now = datetime.now(jst_tz)
	month = now.month
	day = now.day
	
	# 2月1日～4月5日の範囲判定
	if month == 2 and day >= 1:
		return True
	elif month == 3:
		return True
	elif month == 4 and day <= 5:
		return True
	else:
		return False


def sync_member_lists(
	member_role_ids: list[str],
	obog_role_ids: list[str],
	admin_role_ids: list[str],
	pre_member_role_id: str | None,
	members: dict[str, list[dict[str, Any]]],
	sub_user_role_ids: list[str] | None = None,
	discord_managed_assignments: dict[str, list[str]] | None = None,
	audit: AuditContext | None = None,
) -> dict[str, Any]:
	"""
	Discord ロール情報と user_memberships を比べる。admin の行だけを差分同期し、ほかの種別は差分を返すだけにする。

	member / sub_user / obog / pre_member は user_memberships を正とし、管理画面の割当の保存を変更の入口とする（#251）。
	sync で書き込むと、push が失敗して Discord にロールが残っているときに、失効した行が復活するため、書き込まない。
	書き込まない種別は、保存で更新する種別（SAVE_MANAGED_TYPES）と同じものとし、それ以外（admin）を書き込む。
	定義を 1 か所にして、どちらにも入らない種別や、両方に入る種別ができないようにする。

	admin は、Discord でその種別のロールを持つメンバーの集合と DB の行を比べ、
	Discord にいなくなった行だけを削除し、新しく現れたメンバーだけを追加する。
	既存の行は残すため、assigned_by / assigned_at は保たれる。
	対応するロールが Discord に見つからない種別は、書き込みも差分の計算もせず、警告ログだけ出す。

	Parameters:
	- member_role_ids: member ロール ID のリスト
	- obog_role_ids: OBOG ロール ID のリスト
	- admin_role_ids: admin ロール ID のリスト
	- pre_member_role_id: pre-member ロール ID（持っている場合）
	- members: role_id -> [members] のマッピング（fetch_all_guild_members の結果から組み立てる）
	- sub_user_role_ids: sub_user（sub垢）ロール ID のリスト
	- discord_managed_assignments: Bot が操作できないロールの role_id -> [Discord でそのロールを持つ Discord ID]。
	  role_manifests に登録済みのロールだけ、割当（role_member_assignments）を同じトランザクションで Discord に合わせる（#239）。
	  None なら割当に触れない
	- audit: 渡すと、割当の変更を監査ログに記録する

	Returns:
	- 同期後の種別ごとの全行と、書き込まない種別の差分
	  {
		'member_list': [user_memberships records],
		'sub_user_list': [user_memberships records],
		'admin_list': [user_memberships records],
		'pre_member_list': [user_memberships records],
		'obog_list': [user_memberships records],
		'diff': {
			'member' | 'sub_user' | 'obog' | 'pre_member': {
				'discord_only': [Discord でロールを持つが行がない Discord ID],
				'db_only': [行があるが Discord でロールを持たない Discord ID],
			} | None（ロールが見つからない種別）
		},
		'assignment_sync': {
			'role_ids': [割当を Discord に合わせたロール ID],
			'added': 追加した割当の数,
			'removed': 削除した割当の数,
		} | None（discord_managed_assignments が None の場合）
	  }
	"""
	# Validation: すべての role_id がメンバーデータを持つことを確認
	expected_role_ids = set(member_role_ids + obog_role_ids + admin_role_ids)
	if pre_member_role_id:
		expected_role_ids.add(pre_member_role_id)
	# sub_user_role_ids が指定されていれば期待値に含める
	if sub_user_role_ids:
		expected_role_ids.update(sub_user_role_ids)
	
	provided_role_ids = set(members.keys())
	
	# 欠落している role_id をチェック
	missing_role_ids = expected_role_ids - provided_role_ids
	if missing_role_ids:
		error_msg = f"Missing members data for role_ids: {missing_role_ids}. Aborting sync to prevent data loss."
		logger.error(error_msg)
		raise ValueError(error_msg)

	sync_targets = [
		(member_role_ids, MembershipType.MEMBER, 'member_list'),
		(sub_user_role_ids or [], MembershipType.SUB_USER, 'sub_user_list'),
		(obog_role_ids, MembershipType.OBOG, 'obog_list'),
		(admin_role_ids, MembershipType.ADMIN, 'admin_list'),
		([pre_member_role_id] if pre_member_role_id else [], MembershipType.PRE_MEMBER, 'pre_member_list'),
	]

	with _connect() as conn:
		with conn.cursor() as cur:
			result: dict[str, Any] = {}
			diff: dict[str, dict[str, list[str]] | None] = {}
			for role_ids, m_type, list_key in sync_targets:
				if not role_ids:
					logger.warning(
						"sync_member_lists: no Discord role matched for membership_type='%s'; left unchanged",
						m_type,
					)
					if m_type in SAVE_MANAGED_TYPES:
						diff[m_type] = None
				elif m_type in SAVE_MANAGED_TYPES:
					diff[m_type] = _membership_diff(cur, m_type, _role_member_ids(role_ids, members))
				else:
					_sync_membership_type(cur, m_type, _role_member_ids(role_ids, members))
				result[list_key] = _fetch_membership_rows(cur, m_type)
			result['diff'] = diff
			result['assignment_sync'] = (
				_sync_discord_managed_assignments(cur, discord_managed_assignments, audit)
				if discord_managed_assignments is not None else None
			)

			conn.commit()

			logger.info(
				"sync_member_lists completed: member=%d, sub_user=%d, admin=%d, pre_member=%d, obog=%d",
				len(result['member_list']), len(result['sub_user_list']), len(result['admin_list']),
				len(result['pre_member_list']), len(result['obog_list']),
			)

			return result


def _sync_discord_managed_assignments(
	cur: Any,
	assignments: dict[str, list[str]],
	audit: AuditContext | None,
) -> dict[str, Any]:
	"""Bot が操作できないロールの割当を、呼び出し元のトランザクションで Discord の状態に合わせる（#239）。

	role_manifests にないロールの割当は作らない。
	"""
	cur.execute("SELECT role_id FROM role_manifests WHERE role_id = ANY(%s)", (sorted(assignments),))
	role_ids = sorted(row[0] for row in cur.fetchall())
	changes = replace_role_assignments(cur, {role_id: assignments[role_id] for role_id in role_ids})
	insert_audit_logs(cur, audit, role_assignment_audit_logs(changes))
	summary = {
		"role_ids": role_ids,
		"added": sum(len(added) for added, _ in changes.values()),
		"removed": sum(len(removed) for _, removed in changes.values()),
	}
	logger.info(
		"sync_member_lists: discord-managed role assignments: roles=%d added=%d removed=%d",
		len(role_ids), summary["added"], summary["removed"],
	)
	return summary


def _role_member_ids(role_ids: list[str], members: dict[str, list[dict[str, Any]]]) -> set[str]:
	"""role_ids のいずれかのロールを持つメンバーの Discord ID の集合を返す。"""
	return {member["user_id"] for role_id in role_ids for member in members.get(role_id, [])}


def _existing_membership_ids(cur: Any, m_type: str) -> set[str]:
	cur.execute("SELECT discord_id FROM user_memberships WHERE membership_type = %s", (m_type,))
	return {row[0] for row in cur.fetchall()}


def _membership_diff(cur: Any, m_type: str, discord_ids: set[str]) -> dict[str, list[str]]:
	"""1 種別分の、Discord でロールを持つメンバーと user_memberships の行の差分を返す（書き込まない）。"""
	existing_ids = _existing_membership_ids(cur, m_type)
	discord_only = sorted(discord_ids - existing_ids)
	db_only = sorted(existing_ids - discord_ids)
	logger.info(
		"sync_member_lists: membership_type='%s' not written; discord_only=%d db_only=%d",
		m_type, len(discord_only), len(db_only),
	)
	return {"discord_only": discord_only, "db_only": db_only}


def _sync_membership_type(cur: Any, m_type: str, desired_ids: set[str]) -> tuple[set[str], set[str]]:
	"""1 種別分の user_memberships を、desired_ids（その種別であるべき Discord ID の集合）に合わせて差分更新する。

	追加した Discord ID と、削除した Discord ID の集合を返す。
	"""
	existing_ids = _existing_membership_ids(cur, m_type)

	removed_ids = existing_ids - desired_ids
	added_ids = desired_ids - existing_ids
	if removed_ids:
		cur.execute(
			"DELETE FROM user_memberships WHERE membership_type = %s AND discord_id = ANY(%s)",
			(m_type, sorted(removed_ids)),
		)
	for discord_id in sorted(added_ids):
		cur.execute(
			"""
			INSERT INTO user_memberships (discord_id, membership_type, assigned_at, created_at)
			VALUES (%s, %s, now(), now())
			ON CONFLICT (discord_id, membership_type) DO NOTHING
			""",
			(discord_id, m_type),
		)
	logger.info(
		"user_memberships synced: membership_type='%s' added=%d removed=%d",
		m_type, len(added_ids), len(removed_ids),
	)
	return added_ids, removed_ids


def set_admin_membership(discord_id: str, is_admin_in_discord: bool, audit: AuditContext | None = None) -> bool:
	"""1 人分の admin の行を、Discord で admin ロールを持っているかに合わせる（#252）。ほかの種別の行には触れない。

	既存の行は残すため、assigned_by / assigned_at は保たれる。
	行を追加または削除したときだけ、同じトランザクションで監査ログに記録し、True を返す。
	"""
	with _connect() as conn:
		with conn.cursor() as cur:
			if is_admin_in_discord:
				cur.execute(
					"""
					INSERT INTO user_memberships (discord_id, membership_type, assigned_at, created_at)
					VALUES (%s, %s, now(), now())
					ON CONFLICT (discord_id, membership_type) DO NOTHING
					RETURNING discord_id
					""",
					(discord_id, MembershipType.ADMIN),
				)
			else:
				cur.execute(
					"DELETE FROM user_memberships WHERE discord_id = %s AND membership_type = %s RETURNING discord_id",
					(discord_id, MembershipType.ADMIN),
				)
			changed = cur.fetchone() is not None
			if changed:
				added, removed = ([MembershipType.ADMIN], []) if is_admin_in_discord else ([], [MembershipType.ADMIN])
				insert_audit_logs(cur, audit, membership_audit_logs(discord_id, added, removed))
		conn.commit()
	return changed


def reconcile_admin_memberships(
	guild_member_ids: set[str], admin_ids: set[str] | None, audit: AuditContext | None = None,
) -> tuple[int, int]:
	"""全員分の admin の行を、Discord の状態に合わせる（#404）。ほかの種別の行には触れない。

	既存の行は残すため、assigned_by / assigned_at は保たれる。変わった行だけを、同じトランザクションで監査ログに記録する。

	Parameters:
	- guild_member_ids: サーバーにいる全員の Discord ID
	- admin_ids: admin ロールを持つ人の Discord ID。判定できないときは None とし、サーバーにいない人の行だけを消す

	Returns: 追加した行の数と、削除した行の数
	"""
	with _connect() as conn:
		with conn.cursor() as cur:
			if admin_ids is None:
				admin_ids = _existing_membership_ids(cur, MembershipType.ADMIN) & guild_member_ids
			added, removed = _sync_membership_type(cur, MembershipType.ADMIN, admin_ids)
			logs = [log for i in sorted(added) for log in membership_audit_logs(i, [MembershipType.ADMIN], [])]
			logs += [log for i in sorted(removed) for log in membership_audit_logs(i, [], [MembershipType.ADMIN])]
			insert_audit_logs(cur, audit, logs)
		conn.commit()
	return len(added), len(removed)


def _fetch_membership_rows(cur: Any, m_type: str) -> list[dict[str, Any]]:
	"""1 種別分の user_memberships の全行を、タイムスタンプを ISO 形式にした辞書で返す。"""
	cur.execute(
		"""
		SELECT discord_id, membership_type, assigned_by, assigned_at, created_at
		FROM user_memberships
		WHERE membership_type = %s
		ORDER BY assigned_at DESC
		""",
		(m_type,),
	)
	return [
		{
			"discord_id": row[0],
			"membership_type": row[1],
			"assigned_by": row[2],
			"assigned_at": row[3].isoformat() if row[3] else None,
			"created_at": row[4].isoformat() if row[4] else None,
		}
		for row in cur.fetchall()
	]


def get_member_lists() -> dict[str, list[dict[str, Any]]]:
	"""user_memberships から membership_type 別にリストを取得."""
	with _connect() as conn:
		with conn.cursor() as cur:
			result = {}
			
			# membership_type ごとにクエリ
			for mem_type in ['member','sub_user','admin','pre_member','obog']:
				cur.execute(
					"""
					SELECT discord_id, assigned_by, assigned_at
					FROM user_memberships
					WHERE membership_type = %s
					ORDER BY assigned_at DESC
					""",
					(mem_type,)
				)
				result[f'{mem_type}_list'] = [
					{
						'discord_id': row[0],
						'assigned_by': row[1],
						'assigned_at': row[2].isoformat() if row[2] else None
					}
					for row in cur.fetchall()
				]
			
			return result


# ==========================================
# user_memberships 用ユーティリティ関数
# ==========================================

def get_user_membership_type(discord_id: str) -> str:
	"""user_memberships から membership_type を取得。
	
	優先順位: admin > member > sub_user > obog > pre_member > none
	"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				f"""
				SELECT membership_type FROM user_memberships 
				WHERE discord_id = %s 
				{MEMBERSHIP_PRIORITY_SQL}
				LIMIT 1
				""",
				(discord_id,)
			)
			row = cur.fetchone()
			return row[0] if row else 'none'


def has_membership(discord_id: str, membership_type: str | tuple[str, ...] | list[str]) -> bool:
	"""指定された discord_id が指定の membership_type を所持しているか判定。"""
	types = [membership_type] if isinstance(membership_type, str) else list(membership_type)
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"SELECT 1 FROM user_memberships WHERE discord_id = %s AND membership_type = ANY(%s) LIMIT 1",
				(discord_id, types)
			)
			return cur.fetchone() is not None


def is_member(discord_id: str) -> bool:
	"""user_memberships で member (または sub_user) か確認."""
	return has_membership(discord_id, (MembershipType.MEMBER, MembershipType.SUB_USER))


def is_admin(discord_id: str) -> bool:
	"""user_memberships で admin か確認."""
	return has_membership(discord_id, MembershipType.ADMIN)


def is_pre_member(discord_id: str) -> bool:
	"""user_memberships で pre_member か確認."""
	return has_membership(discord_id, MembershipType.PRE_MEMBER)


def is_obog(discord_id: str) -> bool:
	"""user_memberships で obog か確認."""
	return has_membership(discord_id, MembershipType.OBOG)


def add_to_user_membership(discord_id: str, membership_type: str) -> None:
	"""user_memberships にメンバーシップを追加。"""
	if membership_type not in MembershipType.ALL:
		raise ValueError(f"Invalid membership_type: {membership_type}")
	
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				INSERT INTO user_memberships (discord_id, membership_type, assigned_at, created_at)
				VALUES (%s, %s, now(), now())
				ON CONFLICT (discord_id, membership_type) DO NOTHING
				""",
				(discord_id, membership_type)
			)
			conn.commit()


def remove_from_user_membership(discord_id: str, membership_type: str) -> None:
	"""user_memberships からメンバーシップを削除。"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"DELETE FROM user_memberships WHERE discord_id = %s AND membership_type = %s",
				(discord_id, membership_type)
			)
			conn.commit()


def get_pre_member_list_v2() -> list[str]:
	"""user_memberships から pre_member の discord_id リストを取得。"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"SELECT discord_id FROM user_memberships WHERE membership_type = 'pre_member' ORDER BY assigned_at DESC"
			)
			return [row[0] for row in cur.fetchall()]


def get_membership_count(membership_type: str | tuple[str, ...] | list[str]) -> int:
	"""指定された membership_type の件数を取得。"""
	types = [membership_type] if isinstance(membership_type, str) else list(membership_type)
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"SELECT COUNT(*) FROM user_memberships WHERE membership_type = ANY(%s)",
				(types,)
			)
			row = cur.fetchone()
			return row[0] if row else 0


def get_member_user_count() -> int:
	"""user_memberships の member 件数。"""
	return get_membership_count(MembershipType.MEMBER)


def get_admin_user_count() -> int:
	"""user_memberships の admin 件数。"""
	return get_membership_count(MembershipType.ADMIN)


def get_pre_member_user_count() -> int:
	"""user_memberships の pre_member 件数。"""
	return get_membership_count(MembershipType.PRE_MEMBER)


@retry_on_deadlock
def register_pre_member(discord_id: str, source: str | None = None, audit: AuditContext | None = None) -> dict[str, Any]:
	"""新しい参加者を user_memberships (pre_member) に登録.

	member / sub_user の行、または sub垢 ロールの割当がある人（サーバーを抜けて再参加した会員など）は、
	pre-member と同時に持てない種別のため、行も割当も作らずに created=False を返す（#276）。
	obog は同時に持てない種別ではないため、判定に含めない。
	Bot が参加時に付けるロールを決められるよう、結果の membership_type で種別を返す（#342）。
	member の行だけがあれば member、それ以外（sub_user の行がある、または sub垢 の割当だけ）は sub_user とする。
	両方の行がある人（既存データ）は、Bot の同期・membership_backfill と同じく sub_user を優先する。

	トランザクションの最初に lock_memberships を取り、確認から書き込みまでを、種別を変えるほかの経路と直列化する。
	デッドロックで失敗した場合は、1 回だけ呼び直す（retry_on_deadlock。#264）。
	
	Args:
		discord_id: Discord user ID
		source: 登録ソース (デフォルト: None)
		audit: 渡すと、ロール割り当てを実際に追加したときに同じトランザクションで監査ログに記録する
		
	Returns:
		{"discord_id": "...", "created": True/False, "membership_type": "pre_member" / "member" / "sub_user"}
	"""
	pre_member_role_id = os.getenv("PRE_MEMBER_ROLE_ID", "").strip()
	sub_user_role_ids = membership_role_ids()[MembershipType.SUB_USER]
	with _connect() as conn:
		with conn.cursor() as cur:
			lock_memberships(cur)

			if is_member_or_sub_user(cur, discord_id, sub_user_role_ids):
				logger.info("register_pre_member: skipped (already member or sub_user)")
				cur.execute(
					"SELECT membership_type FROM user_memberships WHERE discord_id = %s",
					(discord_id,),
				)
				held_types = {row[0] for row in cur.fetchall()}
				is_member = MembershipType.MEMBER in held_types and MembershipType.SUB_USER not in held_types
				return {
					"discord_id": discord_id,
					"created": False,
					"membership_type": MembershipType.MEMBER if is_member else MembershipType.SUB_USER,
					"message": "Already member or sub_user",
					"assigned_at": None,
					"assigned_by": None,
					"pre_member_role_id": pre_member_role_id or None,
					"role_assignment_created": False,
				}

			# Check if already registered as pre_member
			cur.execute(
				"""
				SELECT assigned_at, created_at
				FROM user_memberships
				WHERE discord_id = %s AND membership_type = 'pre_member'
				""",
				(discord_id,)
			)
			existing = cur.fetchone()
			created = False
			assigned_at = None
			created_at = None

			if existing is not None:
				assigned_at, created_at = existing
			else:
				# Insert into user_memberships
				cur.execute(
					"""
					INSERT INTO user_memberships (discord_id, membership_type, assigned_by, assigned_at, created_at)
					VALUES (%s, 'pre_member', %s, now(), now())
					ON CONFLICT (discord_id, membership_type) DO NOTHING
					RETURNING created_at, assigned_at
				""",
					(discord_id, source)
				)

				result = cur.fetchone()
				if result is None:
					conn.commit()
					return {"discord_id": discord_id, "created": False, "message": "Failed to insert"}

				created = True
				created_at, assigned_at = result[0], result[1]

			role_assignment_created = False
			if pre_member_role_id:
				cur.execute(
					"""
					INSERT INTO role_member_assignments (role_id, user_id)
					VALUES (%s, %s)
					ON CONFLICT DO NOTHING
					""",
					(pre_member_role_id, discord_id),
				)
				role_assignment_created = cur.rowcount > 0
				if role_assignment_created:
					insert_audit_logs(cur, audit, member_roles_audit_logs(discord_id, [pre_member_role_id], []))
			else:
				# Keep the registration itself working, but make the missing configuration visible in logs.
				logger.warning("PRE_MEMBER_ROLE_ID is not configured; skipping role_member_assignments insert")
			conn.commit()

			return {
				"discord_id": discord_id,
				"created": created,
				"membership_type": MembershipType.PRE_MEMBER,
				"message": "Already in pre_member" if not created and existing is not None else None,
				"assigned_at": assigned_at.isoformat() if assigned_at else created_at.isoformat() if created_at else None,
				"assigned_by": source,
				"pre_member_role_id": pre_member_role_id or None,
				"role_assignment_created": role_assignment_created,
			}


def expiry_from_assigned_at(assigned_at):
	"""Calculate expiry (UTC) from an assigned_at datetime using fiscal-year logic (4月開始).

	Returns a timezone-aware UTC datetime corresponding to that fiscal year's April 30 23:59:59 JST.
	"""
	if assigned_at is None:
		return None
	jst = ZoneInfo("Asia/Tokyo")
	# Ensure assigned_at is timezone-aware (assume UTC if naive)
	if getattr(assigned_at, "tzinfo", None) is None:
		assigned_at = assigned_at.replace(tzinfo=timezone.utc)
	assigned_jst = assigned_at.astimezone(jst)
	fiscal = assigned_jst.year if assigned_jst.month >= 4 else assigned_jst.year - 1
	expiry_jst = datetime(fiscal + 1, 4, 30, 23, 59, 59, tzinfo=jst)
	return expiry_jst.astimezone(timezone.utc)


def cleanup_expired_prospective_members() -> dict[str, int]:
	"""Remove expired prospective pre-members (assigned_by = 'P').

	Returns a dict with counts: {"removed": n}
	"""
	removed = 0
	now = datetime.now(timezone.utc)
	with _connect() as conn:
		with conn.cursor() as cur:
			# Get pre_member entries from user_memberships (assigned_by = 'P')
			cur.execute(
				"SELECT discord_id, assigned_at FROM user_memberships WHERE membership_type = 'pre_member' AND assigned_by = %s",
				("P",)
			)
			rows = cur.fetchall()
			to_remove = []
			for row in rows:
				discord_id, assigned_at = row[0], row[1]
				expiry = expiry_from_assigned_at(assigned_at)
				if expiry is not None and expiry < now:
					to_remove.append((discord_id, expiry))

			for discord_id, expiry in to_remove:
				cur.execute("DELETE FROM user_memberships WHERE discord_id = %s AND membership_type = 'pre_member'", (discord_id,))
				try:
					cur.execute(
						"INSERT INTO pre_member_removal_log (discord_id, source_flow, expired_at, reason) VALUES (%s, %s, %s, %s)",
						(discord_id, "P", expiry, "Expired prospective member"),
					)
				except Exception:
					# swallow logging errors
					pass
				removed += 1

		conn.commit()

	return {"removed": removed}


# 仮入会フォーム（在学生向け）が作る大学メール。先頭の 1 文字は学生番号の先頭を置き換えたもの（student.py の _generate_student_email）
_STUDENT_EMAIL = re.compile(r"([abcds])([a-z0-9]{7})@aoyama\.ac\.jp")
_STUDENT_NUMBER_HEAD = {"a": "1", "b": "2", "c": "3", "d": "4", "s": "S"}


def student_number_from_email(email: str | None, form_type: str | None) -> str | None:
	"""在学生向けフォームの大学メールから学生番号を求める。ほかの区分や、形式が違うメールは None"""
	if form_type != "aoyama-student":
		return None
	match = _STUDENT_EMAIL.fullmatch((email or "").strip().lower())
	return _STUDENT_NUMBER_HEAD[match[1]] + match[2].upper() if match else None


def fiscal_year_start(now: datetime) -> datetime:
	"""now を含む年度の最初の日時（4 月 1 日 0 時、日本時間）"""
	jst = ZoneInfo("Asia/Tokyo")
	local = now.astimezone(jst)
	return datetime(local.year if local.month >= 4 else local.year - 1, 4, 1, tzinfo=jst)


def get_pre_member_list_with_users(search: str | None = None, include_joined: bool = False) -> list[dict[str, Any]]:
	"""仮入会者の一覧を user_memberships から取得する。

	申請に結び付いた Discord アカウント（#347）は、最後に結び付けた申請の氏名・学生番号・区分を付ける。
	結び付きがない人は、この 3 つが None になる。
	本入会を終えた人の氏名・学生番号は、登録済みのプロフィール（student_profiles）を優先し、なければ申請の値を使う（#422）。

	Args:
		search: discord_id で検索（部分一致）
		include_joined: 今年度に本入会を終えた人（種別が member）も含める（#325）

	Returns:
		[{"discord_id": "...", "assigned_at": "...", "is_paid": bool, "join_status": "completed", ...}, ...]
		assigned_at は仮入会日、joined_at は本入会日。本入会で pre_member の行は消えるため、片方は None になる
	"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				SELECT um.discord_id, um.assigned_at, pi.discord_id IS NOT NULL, um.membership_type,
				       COALESCE(sp.name, jr.name), jr.email, jr.form_type, sp.student_number
				FROM user_memberships um
				LEFT JOIN paid_invitations pi ON pi.discord_id = um.discord_id
				LEFT JOIN student_profiles sp ON sp.discord_id = um.discord_id AND um.membership_type = 'member'
				LEFT JOIN LATERAL (
					SELECT name, email, form_type FROM join_requests
					WHERE discord_id = um.discord_id
					ORDER BY discord_linked_at DESC NULLS LAST, id
					LIMIT 1
				) jr ON true
				WHERE (um.membership_type = 'pre_member'
				       OR (%(include_joined)s AND um.membership_type = 'member' AND um.assigned_at >= %(year_start)s))
				  AND (%(pattern)s::text IS NULL OR um.discord_id ILIKE %(pattern)s)
				ORDER BY um.assigned_at DESC NULLS LAST, um.discord_id
				""",
				{
					"include_joined": include_joined,
					"year_start": fiscal_year_start(datetime.now(timezone.utc)),
					"pattern": f"%{search}%" if search else None,
				},
			)
			rows = cur.fetchall()

	results: dict[str, dict[str, Any]] = {}
	for discord_id, assigned_at, is_paid, membership_type, name, email, form_type, profile_number in rows:
		joined = membership_type == MembershipType.MEMBER
		# 両方の行が残っている人は、本入会を終えた人として 1 行にする
		if discord_id in results and not joined:
			continue
		date = assigned_at.isoformat() if assigned_at else None
		results[discord_id] = {
			"discord_id": discord_id,
			"assigned_at": None if joined else date,
			"joined_at": date if joined else None,
			"join_status": "completed" if joined else "not_applied",
			"is_paid": is_paid,
			"name": name,
			"student_number": profile_number or student_number_from_email(email, form_type),
			"form_type": form_type,
			"discord_username": None,  # Will be populated by API with Discord API call
		}
	return list(results.values())


@retry_on_deadlock
def add_to_member_list(
	discord_id: str,
	assigned_by: str,
	note: str | None = None,
	audit: AuditContext | None = None,
) -> dict[str, Any]:
	"""pre_member を member に昇格（user_memberships で管理）。
	同時に paid_invitations にも登録する。

	同じトランザクションで、ロールの割当も種別に合わせる（#251）。
	sub_user の行または sub垢 の割当がある人は、member と sub垢 の両方を持つことになるため ValueError を送出する。
	member ロール（MEMBER_ROLE_IDS）の割当を追加し、pre-member ロール（PRE_MEMBER_ROLE_ID）の割当を外す。
	audit を渡すと、実際に変えた割当を監査ログに記録する。Discord への反映は次の push で行う。

	トランザクションの最初に lock_memberships を取り、sub垢 の確認から書き込みまでを、種別を変えるほかの経路と直列化する。
	デッドロックで失敗した場合は、1 回だけ呼び直す（retry_on_deadlock。#264）。
	
	Args:
		discord_id: Discord user ID
		assigned_by: admin's discord_id or user_id
		note: Optional note for paid_invitations
		audit: 割当の変更を記録する監査ログの文脈
		
	Returns:
		{"discord_id": "...", "added_to_member_list": True/False}
	"""
	configured = membership_role_ids()
	member_role_ids = configured[MembershipType.MEMBER]
	pre_member_role_ids = configured[MembershipType.PRE_MEMBER]
	sub_user_role_ids = configured[MembershipType.SUB_USER]
	with _connect() as conn:
		with conn.cursor() as cur:
			# 管理画面の保存で sub垢 を付ける処理と並行して、member と sub垢 の両方を持つ状態にならないよう、
			# 確認より前に共通のロックを取る（#264）
			lock_memberships(cur)

			# Check if already member in user_memberships
			cur.execute(
				"SELECT 1 FROM user_memberships WHERE discord_id = %s AND membership_type = 'member'",
				(discord_id,)
			)
			if cur.fetchone() is not None:
				return {"discord_id": discord_id, "added_to_member_list": False, "message": "Already member"}

			# sub垢 の人を member にすると、member と sub垢 の両方を持つ状態になるため拒否する（#251）
			cur.execute(
				"SELECT 1 FROM user_memberships WHERE discord_id = %s AND membership_type = 'sub_user'",
				(discord_id,),
			)
			is_sub_user = cur.fetchone() is not None
			if not is_sub_user and sub_user_role_ids:
				cur.execute(
					"SELECT 1 FROM role_member_assignments WHERE user_id = %s AND role_id = ANY(%s)",
					(discord_id, list(sub_user_role_ids)),
				)
				is_sub_user = cur.fetchone() is not None
			if is_sub_user:
				raise ValueError("sub_user cannot be added as member")
			
			# Add to user_memberships as member
			cur.execute(
				"""
				INSERT INTO user_memberships (discord_id, membership_type, assigned_by, assigned_at, created_at)
				VALUES (%s, 'member', %s, now(), now())
				ON CONFLICT (discord_id, membership_type) DO NOTHING
				RETURNING created_at, assigned_at
				""",
				(discord_id, assigned_by)
			)
			result = cur.fetchone()
			
			# Also register in paid_invitations if not already there
			cur.execute(
				"SELECT discord_id FROM paid_invitations WHERE discord_id = %s",
				(discord_id,)
			)
			if cur.fetchone() is None:
				cur.execute(
					"""
					INSERT INTO paid_invitations (discord_id, note, assigned_by, assigned_at)
					VALUES (%s, %s, %s, now())
					""",
					(discord_id, note, assigned_by)
				)
			
			# Remove from pre_member membership if present
			cur.execute(
				"DELETE FROM user_memberships WHERE discord_id = %s AND membership_type = 'pre_member'",
				(discord_id,)
			)

			# 割当を種別に合わせる。行だけを作ると、push のたびに Discord の member ロールが外され、
			# reconcile で付け直される（#251）
			added_role_ids: list[str] = []
			for role_id in member_role_ids:
				cur.execute(
					"INSERT INTO role_member_assignments (role_id, user_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
					(role_id, discord_id),
				)
				if cur.rowcount > 0:
					added_role_ids.append(role_id)
			removed_role_ids: list[str] = []
			for role_id in pre_member_role_ids:
				cur.execute(
					"DELETE FROM role_member_assignments WHERE role_id = %s AND user_id = %s",
					(role_id, discord_id),
				)
				if cur.rowcount > 0:
					removed_role_ids.append(role_id)
			insert_audit_logs(cur, audit, member_roles_audit_logs(discord_id, added_role_ids, removed_role_ids))

			conn.commit()
			
			return {
				"discord_id": discord_id,
				"added_to_member_list": True,
				"created_at": result[0].isoformat() if result and result[0] else None
			}


def register_paid_invitation(
	discord_id: str,
	note: str | None = None,
	assigned_by: str | None = None,
) -> dict[str, Any]:
	"""入会費支払い済みユーザーを paid_invitations に登録。
	
	Args:
		discord_id: Discord user ID
		note: Payment method or note
		assigned_by: admin's discord_id or user_id
		
	Returns:
		{"discord_id": "...", "created": True/False}
	"""
	# assigned_by が None の場合はデフォルト値を使用
	final_assigned_by = assigned_by or "unknown"
	# 対象者・登録者の Discord ID はログに出さない
	_log_db_access("register_paid_invitation", {"note": note})

	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute(
				"""
				INSERT INTO paid_invitations (discord_id, note, assigned_by)
				VALUES (%s, %s, %s)
				ON CONFLICT (discord_id) DO UPDATE SET note = EXCLUDED.note, assigned_by = EXCLUDED.assigned_by, assigned_at = now()
				RETURNING id, created_at, assigned_at
				""",
				(discord_id, note, final_assigned_by)
			)
			result = cur.fetchone()
			conn.commit()
			
			return {
				"discord_id": discord_id,
				"created": True,
				"assigned_at": result[2].isoformat() if result[2] else None,
				"assigned_by": final_assigned_by
			}
