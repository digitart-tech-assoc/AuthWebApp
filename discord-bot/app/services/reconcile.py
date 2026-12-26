"""役割: 差分同期ロジック

このモジュールでは Discord Bot がバックエンドの user_memberships を取得し、
Discord 側のロール付与/剥奪を行います。

user_memberships（DB）を正とし、各リストのユーザーに対応するロールを付与する。
- member_list: member ロール（MEMBER_ROLE_IDS）
- sub_user_list: sub垢 ロール（SUB_USER_ROLE_IDS）。member ロールは付けない（#251）
- pre_member_list（member・sub_user を除く）: pre-member ロール
剥奪は、メンバー・sub_user になったユーザーの pre-member ロールだけを行う。
リストにいないユーザーのロールは外さない。DB の割り当て（role_member_assignments）に
合わせて外すのは POST /api/v1/roles/push の役割。

付け外しの前に全メンバーの現在のロールを取得し、変更が必要な人にだけ送る。変わったロールは Backend に送って
監査ログに記録する（#229）。
"""

from __future__ import annotations

import asyncio
import logging
import os

import httpx

from app.services.role_audit import OP_RECONCILE, ROLE_CHANGE_LOCK, record_role_changes

logger = logging.getLogger(__name__)


BACKEND_URL = os.getenv("BACKEND_URL", "http://backend:8000")
SHARED_SECRET = os.getenv("SHARED_SECRET", "")
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "")
DISCORD_GUILD_ID = os.getenv("DISCORD_GUILD_ID", "")
PRE_MEMBER_ROLE_ID = os.getenv("PRE_MEMBER_ROLE_ID", "")
MEMBER_ROLE_IDS = os.getenv("MEMBER_ROLE_IDS", "")  # comma separated
SUB_USER_ROLE_IDS = os.getenv("SUB_USER_ROLE_IDS", "")  # comma separated（sub垢 ロール）

# 429 を受けたときに再試行する最大回数と、1 回の待ち時間の上限（秒）。Backend の app/core/config.py と同じ値にする
RATE_LIMIT_MAX_RETRIES = 3
RATE_LIMIT_MAX_WAIT_SECONDS = 10.0


async def _add_role(client: httpx.AsyncClient, user_id: str, role_id: str) -> tuple[bool, int, str | None]:
	url = f"https://discord.com/api/v10/guilds/{DISCORD_GUILD_ID}/members/{user_id}/roles/{role_id}"
	try:
		resp = await client.put(url, headers={"Authorization": f"Bot {DISCORD_TOKEN}"})
		return (resp.status_code in (200, 201, 204), resp.status_code, resp.text)
	except Exception as e:
		return (False, 0, str(e))


async def _remove_role(client: httpx.AsyncClient, user_id: str, role_id: str) -> tuple[bool, int, str | None]:
	url = f"https://discord.com/api/v10/guilds/{DISCORD_GUILD_ID}/members/{user_id}/roles/{role_id}"
	try:
		resp = await client.delete(url, headers={"Authorization": f"Bot {DISCORD_TOKEN}"})
		return (resp.status_code in (200, 201, 204), resp.status_code, resp.text)
	except Exception as e:
		return (False, 0, str(e))


def _retry_after_seconds(response: httpx.Response) -> float | None:
	"""429 の応答から、待つ秒数を取り出す。分からなければ None を返す。"""
	try:
		return max(float(response.json()["retry_after"]), 0.0)
	except Exception:
		return None


async def _get_with_rate_limit(client: httpx.AsyncClient, url: str, **kwargs) -> httpx.Response:
	"""GET を送り、429 なら retry_after だけ待って再試行する。待てない・回数を使い切ったときは、最後の 429 を返す。"""
	retries = 0
	while True:
		response = await client.get(url, **kwargs)
		if response.status_code != 429:
			return response
		wait = _retry_after_seconds(response)
		if wait is None or wait > RATE_LIMIT_MAX_WAIT_SECONDS or retries >= RATE_LIMIT_MAX_RETRIES:
			return response
		retries += 1
		logger.warning("Reconcile: rate limited; retrying in %.2fs (%d/%d)", wait, retries, RATE_LIMIT_MAX_RETRIES)
		await asyncio.sleep(wait)


async def _fetch_current_roles(client: httpx.AsyncClient) -> dict[str, set[str]] | None:
	"""サーバーの全メンバーの Discord ID -> ロール ID を返す。取得できなければ None を返す。"""
	url = f"https://discord.com/api/v10/guilds/{DISCORD_GUILD_ID}/members"
	current: dict[str, set[str]] = {}
	after = "0"
	try:
		while True:
			resp = await _get_with_rate_limit(
				client, url, params={"limit": 1000, "after": after}, headers={"Authorization": f"Bot {DISCORD_TOKEN}"},
			)
			resp.raise_for_status()
			page = resp.json()
			current.update({m["user"]["id"]: set(m["roles"]) for m in page})
			if len(page) < 1000:
				return current
			after = page[-1]["user"]["id"]
	except Exception as e:
		logger.warning("Reconcile: failed to fetch the current roles (%s)", type(e).__name__)
		return None


async def run_reconcile(request_id: str | None = None) -> dict:
	"""Fetch member/pre_member lists from backend and reconcile roles in Discord.

	request_id は、呼び出し元の push と同じ値で監査ログに記録するために使う。
	現在のロールを取得できないときは、これまでどおり対象者全員に送る。実際に変わったか分からないため、記録はしない。
	同時に呼ばれたときは 1 つずつ実行する。重なると、1 回の変更を両方が記録するため。

	Returns a summary dict with counts and any errors encountered.
	"""
	async with ROLE_CHANGE_LOCK:
		result, changes = await _reconcile_roles()
	await record_role_changes(OP_RECONCILE, changes, request_id)
	return result


async def _reconcile_roles() -> tuple[dict, list[dict]]:
	"""ロールを付け外しし、(結果, 監査ログに記録する変更) を返す。"""
	if not BACKEND_URL or not SHARED_SECRET:
		return {"ok": False, "error": "BACKEND_URL or SHARED_SECRET not configured"}, []
	if not DISCORD_TOKEN or not DISCORD_GUILD_ID:
		return {"ok": False, "error": "DISCORD_TOKEN or DISCORD_GUILD_ID not configured"}, []

	member_role_ids = [r.strip() for r in MEMBER_ROLE_IDS.split(",") if r.strip()]
	sub_user_role_ids = [r.strip() for r in SUB_USER_ROLE_IDS.split(",") if r.strip()]

	async with httpx.AsyncClient(timeout=20.0) as client:
		# 1) Get lists from backend internal endpoint
		try:
			resp = await client.get(
				f"{BACKEND_URL}/api/v1/members/internal/lists",
				headers={"Authorization": f"Bearer {SHARED_SECRET}"},
				timeout=10.0,
			)
		except Exception as e:
			return {"ok": False, "error": f"failed to fetch lists: {e}"}, []

		if resp.status_code != 200:
			return {"ok": False, "error": f"lists fetch failed: {resp.status_code}", "body": resp.text}, []

		payload = resp.json()
		data = payload.get("data") if isinstance(payload, dict) and payload.get("data") is not None else payload
		lists = data or {}

		member_list = [str(x.get("discord_id")) for x in lists.get("member_list", [])]
		sub_user_list = [str(x.get("discord_id")) for x in lists.get("sub_user_list", [])]
		# pre-member ロールを外す対象（member と sub_user）。member ロールを付けるのは member_list だけ（#251）
		combined_member_targets = set(member_list) | set(sub_user_list)
		pre_member_list = [str(x.get("discord_id")) for x in lists.get("pre_member_list", [])]

		# (付けるなら True・外すなら False, Discord ID, ロール ID)
		operations: list[tuple[bool, str, str]] = []

		# 2) Ensure members/sub-users do not have pre-member role
		if PRE_MEMBER_ROLE_ID:
			operations += [(False, uid, PRE_MEMBER_ROLE_ID) for uid in combined_member_targets]

		# 2-B) Ensure members have member roles（sub_user には付けない。member と sub垢 の両方を持つ状態は正常ではないため, #251）
		# member と sub_user の両方の行がある人（既存データ）も sub_user として扱う
		operations += [(True, uid, rid) for uid in set(member_list) - set(sub_user_list) for rid in member_role_ids]

		# 2-C) Ensure sub-users have sub-user (sub垢) roles
		operations += [(True, uid, rid) for uid in sub_user_list for rid in sub_user_role_ids]

		# 3) Ensure pre-members have pre_member role (if not members or sub-users)
		if PRE_MEMBER_ROLE_ID:
			operations += [(True, uid, PRE_MEMBER_ROLE_ID) for uid in pre_member_list if uid not in combined_member_targets]

		current = await _fetch_current_roles(client)
		if current is not None:
			# サーバーにいない人と、すでに望む状態の人には送らない
			operations = [
				(add, uid, rid) for add, uid, rid in operations if uid in current and (rid in current[uid]) != add
			]

		added = 0
		removed = 0
		errors: list[str] = []
		changes: dict[str, dict] = {}
		for add, uid, role_id in operations:
			ok, status, body = await (_add_role if add else _remove_role)(client, uid, role_id)
			if ok:
				added += add
				removed += not add
				change = changes.setdefault(uid, {"discord_id": uid, "added": [], "removed": []})
				change["added" if add else "removed"].append(role_id)
			elif status != 404:
				errors.append(f"{'add' if add else 'remove'} role {role_id} {'to' if add else 'from'} {uid} failed: {status} {body}")

	result = {"ok": len(errors) == 0, "added": added, "removed": removed, "errors": errors}
	return result, list(changes.values()) if current is not None else []
