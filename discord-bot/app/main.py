"""役割: Bot起動エントリ"""

from __future__ import annotations

import asyncio
import logging
import os

import discord
import httpx
import uvicorn
from discord.ext import commands, tasks
from fastapi import FastAPI

from app.services.role_audit import OP_MEMBER_JOIN, ROLE_CHANGE_LOCK, record_role_changes
from app.shared_secret import validate_shared_secret
from app.web.internal_api import router as internal_router
from app.year_end import handle_year_end_button


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "")
BOT_PREFIX = os.getenv("BOT_PREFIX", "!")
BOT_PORT = int(os.getenv("BOT_PORT", "8000"))
DISCORD_GUILD_ID = os.getenv("DISCORD_GUILD_ID", "")
PRE_MEMBER_ROLE_ID = os.getenv("PRE_MEMBER_ROLE_ID", "")
MEMBER_ROLE_IDS = os.getenv("MEMBER_ROLE_IDS", "")  # カンマ区切り（会員ロール）
SUB_USER_ROLE_IDS = os.getenv("SUB_USER_ROLE_IDS", "")  # カンマ区切り（sub垢 ロール）
OBOG_ROLE_IDS = os.getenv("OBOG_ROLE_IDS", "")  # カンマ区切り（OB/OG ロール）
ADMIN_ROLE_IDS = os.getenv("ADMIN_ROLE_IDS", "")  # カンマ区切り（admin ロール）
BACKEND_URL = os.getenv("BACKEND_URL", "http://backend:8000")
SHARED_SECRET = os.getenv("SHARED_SECRET", "")
# Backend は Discord API で取り直してから応答し、前の処理が終わるのを待つこともあるため、長めに取る
ADMIN_SYNC_TIMEOUT_SECONDS = 30.0
# 全員分の照合は、Backend がメンバーの一覧を取得し終わるまで待つ
ADMIN_RECONCILE_TIMEOUT_SECONDS = 120.0
ADMIN_RECONCILE_INTERVAL_HOURS = 1
# 失敗したときに、次に送るまで待つ秒数。Backend の再デプロイや Discord API の一時的なエラーが収まるのを待つ
ADMIN_SYNC_RETRY_DELAYS_SECONDS = (5.0, 30.0, 120.0)
# 稼働環境。production のときは SHARED_SECRET が弱いと起動しない（#80）
BOT_ENV = os.getenv("BOT_ENV", "").strip().lower()

# サーバー参加時に、実行中の reconcile が終わるのを待つ時間の上限（秒）。超えたら、記録の正確さより付与を優先して先に進む
JOIN_LOCK_TIMEOUT_SECONDS = 3.0

intents = discord.Intents.default()
intents.guilds = True
intents.members = True
bot = commands.Bot(command_prefix=BOT_PREFIX, intents=intents)

app = FastAPI(title="AuthWebApp Discord Bot", version="0.1.0")
app.include_router(internal_router)


@bot.event
async def on_ready() -> None:
	logger.info("Discord bot ready: %s", bot.user)

	# Start daily cleanup loop after bot is ready to avoid running network calls
	# before dependent services (like backend) are reachable.
	try:
		if not daily_cleanup.is_running():
			daily_cleanup.start()
	except Exception:
		logger.exception("Failed to start daily_cleanup task")

	# 起動時と再接続時（停止中・切断中の変更を受け取れていない）は、次の定期実行を待たずに照合する（#404）
	if admin_reconcile.is_running():
		admin_reconcile.restart()
	else:
		admin_reconcile.start()


@bot.event
async def on_member_join(member: discord.Member) -> None:
	"""サーバーに参加した人を Backend に登録し、会員種別に合うロールを付ける。

	付けるロールは Backend の応答で決めるため、先に登録する（#342）。
	- sub_user: sub垢 ロール（登録済みのサブアカウントの参加・再参加）
	- member: 会員ロール（再参加した会員。それ以外のロールは次の push で割当に合わせて付く。#383）
	- obog: OB/OG ロール（再参加した OB/OG。#368）
	- former: 付けない（別のアカウントに統合した、前のアカウント。#429）
	- pre_member、または Backend に確認できなかったとき: pre-member ロール

	reconcile の実行中は、同じ変更を両方が記録しないよう、JOIN_LOCK_TIMEOUT_SECONDS まで終わるのを待つ（#229）。
	待っている間に会員種別が変わることがあるため、登録と種別の確認は待った後に行う。
	"""
	if not DISCORD_GUILD_ID or not PRE_MEMBER_ROLE_ID:
		logger.warning("DISCORD_GUILD_ID or PRE_MEMBER_ROLE_ID is not configured")
		return
	
	# Only process members joining our configured guild
	if str(member.guild.id) != DISCORD_GUILD_ID:
		logger.info(f"Member {member.id} joined guild {member.guild.id}, not our guild {DISCORD_GUILD_ID}")
		return
	
	waited = ROLE_CHANGE_LOCK.locked()
	acquired = await _acquire_role_change_lock()
	try:
		membership_type = await _register_pre_member(member.id)
		if waited:
			# 待っている間に reconcile が付けたロールを、自分が付けたものとして記録しない
			member = await _refetch_member(member)

		# ユーザー名（str(member)）は個人情報のため出さず、Discord ID のみを出す（docs/logging-and-errors.md）
		if membership_type == "member":
			await _assign_roles(member, MEMBER_ROLE_IDS, "member")
		elif membership_type == "sub_user":
			await _assign_roles(member, SUB_USER_ROLE_IDS, "sub-user")
		elif membership_type == "obog":
			await _assign_roles(member, OBOG_ROLE_IDS, "obog")
		elif membership_type == "former":
			logger.info(f"No role assigned to {member.id}: former account of a merged person")
		else:
			await _assign_roles(member, PRE_MEMBER_ROLE_ID, "pre-member")

	except Exception as e:
		logger.error(f"Failed to process member join for {member.id}: {e}")
	finally:
		if acquired:
			ROLE_CHANGE_LOCK.release()


async def _acquire_role_change_lock() -> bool:
	"""ROLE_CHANGE_LOCK を取る。JOIN_LOCK_TIMEOUT_SECONDS 以内に取れなければ、取らずに False を返す。"""
	try:
		return await asyncio.wait_for(ROLE_CHANGE_LOCK.acquire(), JOIN_LOCK_TIMEOUT_SECONDS)
	except TimeoutError:
		logger.warning("Reconcile is still running; assigning roles to the new member without waiting for it")
		return False


@bot.event
async def on_interaction(interaction: discord.Interaction) -> None:
	# 同じ Bot を開発と本番のサーバーで使うため、ほかのサーバーの操作には応答しない。
	# 先に応答すると、そのサーバーを担当する Bot が応答できず、回答が保存されない（#461）
	if not DISCORD_GUILD_ID or str(interaction.guild_id) != DISCORD_GUILD_ID:
		return
	# custom_id だけで判断するため、Bot の再起動後も、起動前に投稿したボタンを処理できる
	await handle_year_end_button(interaction)


async def _assign_roles(member: discord.Member, configured_ids: str, label: str) -> None:
	"""環境変数のロール ID（カンマ区切り）のうち、サーバーにあるロールだけを付ける。ないロールはエラーログに出す。

	1 件ずつ付け、途中で失敗しても、付いた分は監査ログに記録する（#229）。
	"""
	role_ids = [r.strip() for r in configured_ids.split(",") if r.strip()]
	if not role_ids:
		logger.warning(f"{label} role IDs are not configured; no role assigned to {member.id}")
	roles = []
	for role_id in role_ids:
		role = member.guild.get_role(int(role_id))
		if role:
			roles.append(role)
		else:
			logger.error(f"{label} role {role_id} not found in guild {DISCORD_GUILD_ID}")
	if not roles:
		return
	added = []
	current_ids = {role.id for role in member.roles}
	for role in roles:
		try:
			await member.add_roles(role)
		except Exception as e:
			logger.error(f"Failed to assign {label} role {role.id} to {member.id}: {e}")
			continue
		logger.info(f"Assigned {label} role to {member.id}")
		if role.id not in current_ids:
			added.append(str(role.id))
	if added:
		record_role_changes(OP_MEMBER_JOIN, [{"discord_id": str(member.id), "added": added, "removed": []}])


async def _refetch_member(member: discord.Member) -> discord.Member:
	"""Discord から最新のロールを取り直す。取得できなければ、手元の情報を返す。"""
	try:
		return await member.guild.fetch_member(member.id)
	except Exception as e:
		logger.warning(f"Failed to refetch member {member.id}: {type(e).__name__}")
		return member


async def _register_pre_member(discord_id: int) -> str | None:
	"""Backend に pre_member として登録し、登録後の会員種別を返す。確認できなかったときは None を返す。

	member / sub_user / obog の人と、統合した前のアカウント（former）は登録されず、その種別が返る。
	"""
	try:
		async with httpx.AsyncClient(timeout=5.0) as client:
			response = await client.post(
				f"{BACKEND_URL}/api/v1/members/pre_member/register",
				json={"discord_id": str(discord_id), "source": "P"},
				headers={"Authorization": f"Bearer {SHARED_SECRET}"},
			)
			if response.status_code != 200:
				logger.error(f"Failed to register {discord_id} in pre_member_list: {response.status_code}")
				return None
			membership_type = response.json()["result"].get("membership_type")
			if membership_type in ("member", "sub_user", "obog", "former"):
				logger.info(f"Not registered {discord_id} in pre_member_list: already {membership_type}")
			else:
				logger.info(f"Registered {discord_id} in pre_member_list")
			return membership_type
	except Exception as e:
		logger.error(f"Failed to register {discord_id} in pre_member_list: {e}")
		return None


@bot.event
async def on_member_update(before: discord.Member, after: discord.Member) -> None:
	"""admin ロールが付いた・外れたときだけ、Backend に確認を頼む（#252）。"""
	if not DISCORD_GUILD_ID or str(after.guild.id) != DISCORD_GUILD_ID:
		return
	if _admin_roles_of(before) != _admin_roles_of(after):
		await _notify_admin_change(after.id)


@bot.event
async def on_raw_member_remove(payload: discord.RawMemberRemoveEvent) -> None:
	"""サーバーを抜けた人の admin の行が残らないよう、Backend に確認を頼む（#252）。

	on_member_remove は、Bot のキャッシュにいない人（起動直後など）の退出では呼ばれないため使わない。
	Bot が知っているロールと DB の行が食い違っていても消えるよう、admin ロールの有無では絞らない。
	"""
	if not DISCORD_GUILD_ID or str(payload.guild_id) != DISCORD_GUILD_ID:
		return
	await _notify_admin_change(payload.user.id, left_guild=True)


def _admin_roles_of(member: discord.Member) -> set[str]:
	"""member が持つロールのうち、ADMIN_ROLE_IDS にあるものの ID を返す。"""
	admin_role_ids = {r.strip() for r in ADMIN_ROLE_IDS.split(",") if r.strip()}
	return admin_role_ids & {str(role.id) for role in member.roles}


async def _notify_admin_change(discord_id: int, left_guild: bool = False) -> None:
	"""admin の行を Discord の状態に合わせるよう Backend に頼む。

	送るのは Discord ID と、退出の通知かどうかだけで、admin かどうかは Backend が Discord API で判定する。
	失敗したときは、次の定期的な照合（admin_reconcile）で直る。
	"""
	target = f"admin membership of {discord_id}"
	result = await _post_admin_sync(
		"sync", {"discord_id": str(discord_id), "left_guild": left_guild}, target, ADMIN_SYNC_TIMEOUT_SECONDS,
	)
	if result is not None:
		logger.info(f"Synced {target}: is_admin={result.get('is_admin')} changed={result.get('changed')}")


@tasks.loop(hours=ADMIN_RECONCILE_INTERVAL_HOURS)
async def admin_reconcile() -> None:
	"""全員分の admin の行を Discord と照合するよう Backend に頼む（#404）。

	Bot の停止中の変更、キャッシュにいない人のロール変更（on_member_update が呼ばれない）、失敗した通知を補う。
	"""
	if not DISCORD_GUILD_ID or not SHARED_SECRET:
		return
	result = await _post_admin_sync("reconcile", None, "all admin memberships", ADMIN_RECONCILE_TIMEOUT_SECONDS)
	if result is None:
		return
	logger.info(f"Reconciled all admin memberships: added={result.get('added')} removed={result.get('removed')}")
	if not result.get("admin_roles_valid"):
		logger.error("ADMIN_ROLE_IDS is not configured correctly; only users who left the guild were reconciled")


async def _post_admin_sync(action: str, body: dict | None, target: str, timeout: float) -> dict | None:
	"""Backend の内部 API（/members/internal/admin/<action>）を呼び、応答を返す。失敗したときはログに残し、None を返す。

	通信エラー・タイムアウト・5xx のときは、間隔を空けて送り直す。Backend は毎回 Discord の状態を取り直すため、
	送り直しても古い状態にはならない。設定の誤り（400）などは送り直しても直らないため、対象にしない。
	"""
	try:
		async with httpx.AsyncClient(timeout=timeout) as client:
			for delay in (*ADMIN_SYNC_RETRY_DELAYS_SECONDS, None):
				try:
					response = await client.post(
						f"{BACKEND_URL}/api/v1/members/internal/admin/{action}",
						json=body,
						headers={"Authorization": f"Bearer {SHARED_SECRET}"},
					)
				except httpx.TransportError as e:
					failure, retryable = type(e).__name__, True
				else:
					if response.status_code == 200:
						return response.json()
					failure, retryable = str(response.status_code), response.status_code >= 500
				if not retryable or delay is None:
					logger.error(f"Failed to sync {target}: {failure}")
					return None
				logger.warning(f"Retrying to sync {target} in {delay:g}s: {failure}")
				await asyncio.sleep(delay)
	except Exception as e:
		logger.error(f"Failed to sync {target}: {type(e).__name__}")
	return None


async def run_bot_if_configured() -> None:
	if not DISCORD_TOKEN:
		logger.warning("DISCORD_TOKEN is not set. Run API-only mode.")
		while True:
			await asyncio.sleep(3600)
	await bot.start(DISCORD_TOKEN)


async def run_web_api() -> None:
	config = uvicorn.Config(app, host="0.0.0.0", port=BOT_PORT, log_level="info")
	server = uvicorn.Server(config)
	await server.serve()


async def main() -> None:
	validate_shared_secret(BOT_ENV)
	await asyncio.gather(run_web_api(), run_bot_if_configured())


@tasks.loop(hours=24)
async def daily_cleanup():
	"""Call backend cleanup endpoint once a day to remove expired prospective pre-members."""
	import httpx
	if not BACKEND_URL or not SHARED_SECRET:
		logger.debug("Skipping daily cleanup: BACKEND_URL or SHARED_SECRET not configured")
		return
	try:
		async with httpx.AsyncClient(timeout=10.0) as client:
			resp = await client.post(
				f"{BACKEND_URL}/api/v1/members/pre_member/cleanup",
				headers={"Authorization": f"Bearer {SHARED_SECRET}"},
			)
			if resp.status_code == 200:
				logger.info("Daily cleanup executed: %s", resp.json())
			else:
				logger.error("Daily cleanup failed: %s", resp.status_code)
	except Exception as e:
		logger.exception("Error while running daily cleanup: %s", e)


if __name__ == "__main__":
	asyncio.run(main())
