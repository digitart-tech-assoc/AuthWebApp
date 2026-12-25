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
BACKEND_URL = os.getenv("BACKEND_URL", "http://backend:8000")
SHARED_SECRET = os.getenv("SHARED_SECRET", "")
# 稼働環境。production のときは SHARED_SECRET が弱いと起動しない（#80）
BOT_ENV = os.getenv("BOT_ENV", "").strip().lower()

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


@bot.event
async def on_member_join(member: discord.Member) -> None:
	"""サーバーに参加した人を Backend に登録し、会員種別に合うロールを付ける。

	付けるロールは Backend の応答で決めるため、先に登録する（#342）。
	- sub_user: sub垢 ロール（登録済みのサブアカウントの参加・再参加）
	- member: 会員ロール（再参加した会員。それ以外のロールは次の push で割当に合わせて付く。#383）
	- pre_member、または Backend に確認できなかったとき: pre-member ロール
	"""
	if not DISCORD_GUILD_ID or not PRE_MEMBER_ROLE_ID:
		logger.warning("DISCORD_GUILD_ID or PRE_MEMBER_ROLE_ID is not configured")
		return
	
	# Only process members joining our configured guild
	if str(member.guild.id) != DISCORD_GUILD_ID:
		logger.info(f"Member {member.id} joined guild {member.guild.id}, not our guild {DISCORD_GUILD_ID}")
		return
	
	try:
		membership_type = await _register_pre_member(member.id)

		# ユーザー名（str(member)）は個人情報のため出さず、Discord ID のみを出す（docs/logging-and-errors.md）
		if membership_type == "member":
			await _assign_roles(member, MEMBER_ROLE_IDS, "member")
		elif membership_type == "sub_user":
			await _assign_roles(member, SUB_USER_ROLE_IDS, "sub-user")
		else:
			await _assign_roles(member, PRE_MEMBER_ROLE_ID, "pre-member")

	except Exception as e:
		logger.error(f"Failed to process member join for {member.id}: {e}")


@bot.event
async def on_interaction(interaction: discord.Interaction) -> None:
	# custom_id だけで判断するため、Bot の再起動後も、起動前に投稿したボタンを処理できる
	await handle_year_end_button(interaction)


async def _assign_roles(member: discord.Member, configured_ids: str, label: str) -> None:
	"""環境変数のロール ID（カンマ区切り）のうち、サーバーにあるロールだけを付ける。ないロールはエラーログに出す。"""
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
	if roles:
		await member.add_roles(*roles)
		logger.info(f"Assigned {label} role to {member.id}")


async def _register_pre_member(discord_id: int) -> str | None:
	"""Backend に pre_member として登録し、登録後の会員種別を返す。確認できなかったときは None を返す。

	member / sub_user の人は登録されず、その種別が返る。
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
			if membership_type in ("member", "sub_user"):
				logger.info(f"Not registered {discord_id} in pre_member_list: already {membership_type}")
			else:
				logger.info(f"Registered {discord_id} in pre_member_list")
			return membership_type
	except Exception as e:
		logger.error(f"Failed to register {discord_id} in pre_member_list: {e}")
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
