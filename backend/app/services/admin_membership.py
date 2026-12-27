"""役割: admin の会員種別（user_memberships）を Discord の状態に合わせる（1 人分: #252、全員分: #404）

admin ロールは Discord で直接付け外しするため、Discord を正とする。
Bot が admin ロールの変更を検知するたび（1 人分）と、起動時・定期的（全員分）に呼ばれ、呼び出しの内容ではなく、Discord API で取り直した結果で判定する。
"""

from __future__ import annotations

import asyncio
import logging

from app.core.config import MembershipType
from app.core.membership_roles import membership_role_ids
from app.db.audit_repository import AuditContext
from app.db.membership_repository import is_admin, reconcile_admin_memberships, set_admin_membership
from app.services.discord_client import fetch_all_guild_members, fetch_guild_member, fetch_guild_roles

logger = logging.getLogger(__name__)

# Discord の取得から DB への書き込みまでを、admin の行を変える処理（このモジュールの処理と /roles/members/sync）の間で直列化する。
# 並行すると、先に取得した古い状態を後から書き込み、外れた admin を復活させることがあるため。
# Backend は 1 プロセスで動かす前提（k8s/deployment.yaml の replicas: 1）で、プロセス内のロックを使う。
admin_membership_lock = asyncio.Lock()


class AdminRoleConfigurationError(Exception):
	"""ADMIN_ROLE_IDS が未設定か、設定したロールが Discord にない。"""


async def sync_admin_membership(
	guild_id: str, token: str, discord_id: str, audit: AuditContext, left_guild: bool = False,
) -> dict[str, bool]:
	"""discord_id の admin の行を、Discord で admin ロールを持っているかに合わせる。

	サーバーにいない人は、ロールの設定によらず、admin ロールを持っていないものとして扱う。
	Discord から取得できなかったとき、サーバーにいる人についてロールの設定が正しくないときは例外を送出し、行を変更しない。

	left_guild はサーバーからの退出の通知であることを表す。admin の行がなければ消すものがないため、Discord に
	問い合わせずに返す（一度に多くの人が抜けたときに、ロックを長く占有しないため）。行があれば Discord の状態で判定する。

	Returns:
		is_admin: Discord で admin ロールを持っているか（left_guild で問い合わせを省いたときは False）
		changed: admin の行を追加または削除したか
	"""
	admin_role_ids = set(membership_role_ids()[MembershipType.ADMIN])

	async with admin_membership_lock:
		# 行の有無はロックの中で見る。外で見ると、処理中の付与が後から追加する行を取りこぼす
		if left_guild and not await asyncio.to_thread(is_admin, discord_id):
			return {"is_admin": False, "changed": False}

		# サーバーにいない人でもロールの一覧を取得し、サーバー ID の誤りを「サーバーにいない」と取り違えないようにする
		# （サーバーが見つからなければ fetch_guild_roles が例外を送出する）
		roles, member = await asyncio.gather(
			fetch_guild_roles(guild_id, token),
			fetch_guild_member(guild_id, discord_id, token),
		)
		if member is not None:
			# ID の設定誤りやロールの削除を「admin ではない」と取り違えて行を消さないよう、ロールの存在を確認する
			# （/roles/members/sync と同じ扱い）
			if not admin_role_ids:
				raise AdminRoleConfigurationError("ADMIN_ROLE_IDS is not configured")
			if not admin_role_ids <= {role["role_id"] for role in roles}:
				raise AdminRoleConfigurationError("ADMIN_ROLE_IDS contains roles that were not found in Discord")

		has_admin_role = member is not None and not admin_role_ids.isdisjoint(member["role_ids"])
		changed = await asyncio.to_thread(set_admin_membership, discord_id, has_admin_role, audit)

	logger.info("sync_admin_membership: is_admin=%s changed=%s", has_admin_role, changed)
	return {"is_admin": has_admin_role, "changed": changed}


async def reconcile_admins(guild_id: str, token: str, audit: AuditContext) -> dict[str, bool | int]:
	"""全員分の admin の行を、Discord で admin ロールを持っているかに合わせる（#404）。

	Bot の停止中の変更など、1 人分の通知（sync_admin_membership）では反映できなかったものを補う。
	Discord から取得できなかったときは例外を送出し、行を変更しない。
	ADMIN_ROLE_IDS の設定が正しくないときは、サーバーにいる人の行を変更せず、サーバーにいない人の行だけを消す。

	Returns:
		admin_roles_valid: ADMIN_ROLE_IDS の設定が正しいか
		added / removed: 追加・削除した admin の行の数
	"""
	admin_role_ids = set(membership_role_ids()[MembershipType.ADMIN])

	async with admin_membership_lock:
		members = await fetch_all_guild_members(guild_id, token)
		# 0 件のまま続けると全員の行が消えるため、取得の失敗とみなす（/roles/members/sync と同じ扱い）
		if not members:
			raise RuntimeError("Discord returned 0 guild members")
		# ロールの存在はメンバーを取得したあとで確認する。先に確認すると、その直後に削除されたロールを
		# 「誰も持っていない」と取り違えて、全員の行を消すことがある
		roles = await fetch_guild_roles(guild_id, token)
		admin_roles_valid = bool(admin_role_ids) and admin_role_ids <= {role["role_id"] for role in roles}
		if not admin_roles_valid:
			logger.error("reconcile_admins: ADMIN_ROLE_IDS is not configured or contains roles not found in Discord")

		admin_ids = {m["user_id"] for m in members if not admin_role_ids.isdisjoint(m["role_ids"])}
		added, removed = await asyncio.to_thread(
			reconcile_admin_memberships,
			{m["user_id"] for m in members}, admin_ids if admin_roles_valid else None, audit,
		)

	logger.info("reconcile_admins: admin_roles_valid=%s added=%d removed=%d", admin_roles_valid, added, removed)
	return {"admin_roles_valid": admin_roles_valid, "added": added, "removed": removed}
