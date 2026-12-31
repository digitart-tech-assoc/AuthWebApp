"""役割: Discord REST APIクライアント"""
from __future__ import annotations

import asyncio
import logging
import os
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx

from app.core.config import (
	DISCORD_API_TIMEOUT,
	DISCORD_MEMBER_FETCH_TIMEOUT,
	DISCORD_RATE_LIMIT_MAX_RETRIES,
	DISCORD_RATE_LIMIT_MAX_WAIT,
)

logger = logging.getLogger(__name__)

DISCORD_API_BASE = "https://discord.com/api/v10"
# メッセージのフラグ SUPPRESS_NOTIFICATIONS。Discord アプリの @silent と同じく、プッシュ・デスクトップ通知を出さない
MESSAGE_FLAG_SUPPRESS_NOTIFICATIONS = 1 << 12

# Bot 自身のユーザー ID はプロセス稼働中に変わらないため、トークンごとに初回取得後はメモリに保持する
_bot_user_id_cache: dict[str, str] = {}


class DiscordAPIError(Exception):
	"""Discord API がエラーを返したことを表す例外。呼び出し側は status_code で HTTP ステータスを判別できる。

	discord_code には、応答本文の code（Discord の JSON エラーコード。例: 30005）があれば入れる。
	"""

	def __init__(self, message: str, status_code: int, discord_code: int | None = None) -> None:
		super().__init__(message)
		self.status_code = status_code
		self.discord_code = discord_code


def _int_color_to_hex(color: int) -> str:
	return f"#{color:06x}"


def _hex_color_to_int(color: str) -> int:
	value = color.strip()
	if value.startswith("#"):
		value = value[1:]
	if not value:
		return 0
	return int(value, 16)


@asynccontextmanager
async def _client_scope(client: httpx.AsyncClient | None, timeout: float) -> AsyncGenerator[httpx.AsyncClient, None]:
	"""呼び出し側から client が渡されればそれを使い回し、なければこの呼び出しの間だけ生成する。"""
	if client is not None:
		yield client
		return
	async with httpx.AsyncClient(timeout=timeout) as new_client:
		yield new_client


def _bucket_reset_after_seconds(response: httpx.Response) -> float | None:
	"""バケットの残り回数が 0 のとき、X-RateLimit-Reset-After（リセットまでの秒数）を返す。それ以外は None。"""
	if response.headers.get("X-RateLimit-Remaining") != "0":
		return None
	header = response.headers.get("X-RateLimit-Reset-After")
	if header is None:
		return None
	try:
		return max(float(header), 0.0)
	except ValueError:
		return None


def _retry_after_seconds(response: httpx.Response) -> float | None:
	"""429 応答から待ち秒数を取り出す。ボディの retry_after（小数）を優先し、なければ Retry-After ヘッダーを使う。"""
	try:
		body = response.json()
	except Exception:
		body = None
	if isinstance(body, dict) and body.get("retry_after") is not None:
		try:
			return max(float(body["retry_after"]), 0.0)
		except (TypeError, ValueError):
			pass
	header = response.headers.get("Retry-After")
	if header is not None:
		try:
			return max(float(header), 0.0)
		except ValueError:
			pass
	return None


# URL 内のスノーフレーク（ギルド / ユーザー / ロール ID）。ログに個人の Discord ID を残さないよう伏せる
_SNOWFLAKE_PATTERN = re.compile(r"\d{15,}")


def redact_snowflakes(text: object) -> str:
	"""ログ出力用に、文字列（例外メッセージ等）に含まれる Discord の ID を `:id` に置き換える。"""
	return _SNOWFLAKE_PATTERN.sub(":id", str(text))


def _loggable_url(url: str) -> str:
	"""ログ出力用に、URL から API のベース部分を除き、ID を `:id` に置き換える。"""
	return redact_snowflakes(url.removeprefix(DISCORD_API_BASE))


async def _request(
	client: httpx.AsyncClient,
	method: str,
	url: str,
	*,
	wait_for_bucket_reset: bool = False,
	**kwargs,
) -> httpx.Response:
	"""Discord API にリクエストを送り、429 を受けたら retry_after だけ待って再試行する。

	待ち秒数が取れない・上限（DISCORD_RATE_LIMIT_MAX_WAIT）を超える・再試行回数（DISCORD_RATE_LIMIT_MAX_RETRIES）を
	使い切った場合は、最後の 429 応答をそのまま返す。エラーとしての扱いは呼び出し側に任せる。
	X-RateLimit-Scope が global / shared の場合も、待ち方は retry_after に従う。

	wait_for_bucket_reset=True のときは、429 以外の応答でも X-RateLimit-Remaining が 0 なら、
	バケットのリセット（X-RateLimit-Reset-After）まで待ってから返す。
	push のように同じバケットへ続けて送る処理で、429 を受ける前に送信ペースを落とすため。
	後に同じバケットへのリクエストが続かない呼び出し（1 回だけ呼ぶ処理や、連続した処理の最後）では
	待っても意味がなく応答が遅れるだけなので、既定では待たない。
	"""
	send = getattr(client, method.lower())
	retries = 0
	while True:
		response = await send(url, **kwargs)
		if response.status_code != 429:
			reset_after = _bucket_reset_after_seconds(response) if wait_for_bucket_reset else None
			if reset_after is not None and 0 < reset_after <= DISCORD_RATE_LIMIT_MAX_WAIT:
				logger.debug(
					"Discord rate limit bucket exhausted: %s %s; waiting %.2fs",
					method.upper(), _loggable_url(url), reset_after,
				)
				await asyncio.sleep(reset_after)
			return response

		wait = _retry_after_seconds(response)
		scope = response.headers.get("X-RateLimit-Scope", "unknown")
		if wait is None or wait > DISCORD_RATE_LIMIT_MAX_WAIT or retries >= DISCORD_RATE_LIMIT_MAX_RETRIES:
			logger.warning(
				"Discord rate limited and giving up: %s %s (scope=%s, retry_after=%s, retries=%d)",
				method.upper(), _loggable_url(url), scope, wait, retries,
			)
			return response

		retries += 1
		logger.warning(
			"Discord rate limited: %s %s (scope=%s); retrying in %.2fs (%d/%d)",
			method.upper(), _loggable_url(url), scope, wait, retries, DISCORD_RATE_LIMIT_MAX_RETRIES,
		)
		await asyncio.sleep(wait)


async def _get_bot_user_id(client: httpx.AsyncClient, token: str, headers: dict[str, str]) -> str:
	"""Bot 自身のユーザー ID を返す。2 回目以降はキャッシュを使い GET /users/@me を呼ばない。"""
	cached = _bot_user_id_cache.get(token)
	if cached is not None:
		return cached
	try:
		me_resp = await _request(client, "GET", f"{DISCORD_API_BASE}/users/@me", headers=headers)
		me_resp.raise_for_status()
		bot_id = me_resp.json()["id"]
	except httpx.HTTPStatusError as e:
		raise Exception(f"Failed to get bot user info: {e.response.status_code} {e}") from e
	_bot_user_id_cache[token] = bot_id
	return bot_id


async def fetch_guild_roles(guild_id: str, token: str, client: httpx.AsyncClient | None = None) -> list[dict]:
	headers = {"Authorization": f"Bot {token}"}
	url = f"{DISCORD_API_BASE}/guilds/{guild_id}/roles"
	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		# Get the bot's own user ID to identify our bot role
		bot_id = await _get_bot_user_id(client, token, headers)

		try:
			response = await _request(client, "GET", url, headers=headers)
			response.raise_for_status()
		except httpx.HTTPStatusError as e:
			error_msg = f"Discord API error {e.response.status_code}: {e}"
			if e.response.status_code == 404:
				error_msg = f"Guild {guild_id} not found or bot not in guild (404). Check DISCORD_GUILD_ID and bot permissions."
			elif e.response.status_code == 403:
				error_msg = f"Bot lacks permission to read roles in guild {guild_id} (403). Check bot scopes/permissions."
			raise Exception(error_msg) from e

	roles = response.json()
	return [
		{
			"role_id": role["id"],
			"name": role["name"],
			"color": _int_color_to_hex(int(role.get("color", 0))),
			"hoist": bool(role.get("hoist", False)),
			"mentionable": bool(role.get("mentionable", False)),
			"permissions": int(role.get("permissions", "0")),
			"position": int(role.get("position", 0)),
			"managed": bool(role.get("managed", False)),
			"is_our_bot": (role.get("tags") or {}).get("bot_id") == bot_id,
		}
		for role in roles
	]


async def fetch_role_ids_with_channel_permissions(
	guild_id: str,
	token: str,
	client: httpx.AsyncClient | None = None,
) -> set[str]:
	"""チャンネル上書きで何らかの権限を許可されているロール ID を取得する。"""
	headers = _headers(token)
	url = f"{DISCORD_API_BASE}/guilds/{guild_id}/channels"
	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		response = await _request(client, "GET", url, headers=headers)
		response.raise_for_status()
		channels = response.json()
		if not isinstance(channels, list):
			raise ValueError("Discord returned an invalid guild channel list")

	role_ids: set[str] = set()
	for channel in channels:
		overwrites = channel.get("permission_overwrites")
		if not isinstance(overwrites, list):
			raise ValueError("Discord returned invalid channel permission overwrites")
		for overwrite in overwrites:
			if int(overwrite.get("type", -1)) == 0 and int(overwrite.get("allow", "0")) != 0:
				role_ids.add(str(overwrite["id"]))
	return role_ids


def _headers(token: str) -> dict[str, str]:
	return {
		"Authorization": f"Bot {token}",
		"Content-Type": "application/json",
	}


async def edit_guild_role(
	guild_id: str,
	role_id: str,
	token: str,
	payload: dict,
	client: httpx.AsyncClient | None = None,
	wait_for_bucket_reset: bool = False,
) -> None:
	url = f"{DISCORD_API_BASE}/guilds/{guild_id}/roles/{role_id}"
	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		response = await _request(client, "PATCH", url, headers=_headers(token), json=payload, wait_for_bucket_reset=wait_for_bucket_reset)

	if response.status_code != 200:
		error_msg = f"Failed to update role {role_id}: HTTP {response.status_code}"
		try:
			error_details = response.json()
			error_msg += f" - {error_details}"
		except Exception:
			error_msg += f" - {response.text}"

		if response.status_code == 403:
			error_msg += "\n[LIKELY CAUSES]\n"
			error_msg += "1. Bot lacks MANAGE_ROLES permission\n"
			error_msg += "2. Bot's role is lower in hierarchy than the target role\n"
			error_msg += "3. Attempting to modify a managed role\n"
			error_msg += f"4. Payload sent: {payload}"

		raise Exception(error_msg)

	response.raise_for_status()


async def create_guild_role(
	guild_id: str,
	token: str,
	payload: dict,
	client: httpx.AsyncClient | None = None,
	wait_for_bucket_reset: bool = False,
) -> dict:
	url = f"{DISCORD_API_BASE}/guilds/{guild_id}/roles"
	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		response = await _request(client, "POST", url, headers=_headers(token), json=payload, wait_for_bucket_reset=wait_for_bucket_reset)

	if response.status_code != 200 and response.status_code != 201:
		error_msg = f"Failed to create role: HTTP {response.status_code}"
		discord_code: int | None = None
		try:
			error_details = response.json()
			error_msg += f" - {error_details}"
			code = error_details.get("code") if isinstance(error_details, dict) else None
			# bool は int のサブクラスのため除く
			if isinstance(code, int) and not isinstance(code, bool):
				discord_code = code
		except Exception:
			error_msg += f" - {response.text}"

		if response.status_code == 403:
			error_msg += "\n[LIKELY CAUSES]\n"
			error_msg += "1. Bot lacks MANAGE_ROLES permission\n"
			error_msg += "2. Guild ID is invalid\n"
			error_msg += f"3. Payload sent: {payload}"

		raise DiscordAPIError(error_msg, response.status_code, discord_code)

	response.raise_for_status()
	role = response.json()
	return {
		"role_id": role["id"],
		"name": role["name"],
		"color": _int_color_to_hex(int(role.get("color", 0))),
		"hoist": bool(role.get("hoist", False)),
		"mentionable": bool(role.get("mentionable", False)),
		"permissions": int(role.get("permissions", "0")),
		"position": int(role.get("position", 0)),
	}


async def delete_guild_role(
	guild_id: str,
	role_id: str,
	token: str,
	client: httpx.AsyncClient | None = None,
	wait_for_bucket_reset: bool = False,
) -> None:
	url = f"{DISCORD_API_BASE}/guilds/{guild_id}/roles/{role_id}"
	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		response = await _request(client, "DELETE", url, headers=_headers(token), wait_for_bucket_reset=wait_for_bucket_reset)

	if response.status_code != 204:
		error_msg = f"Failed to delete role {role_id}: HTTP {response.status_code}"
		try:
			error_details = response.json()
			error_msg += f" - {error_details}"
		except Exception:
			error_msg += f" - {response.text}"

		if response.status_code == 403:
			error_msg += "\n[LIKELY CAUSES]\n"
			error_msg += "1. Bot lacks MANAGE_ROLES permission\n"
			error_msg += "2. Bot's role is lower in hierarchy than the target role\n"
			error_msg += "3. Attempting to delete a managed role (bot/integration role)"

		raise Exception(error_msg)

	response.raise_for_status()


async def reorder_guild_roles(guild_id: str, token: str, positions: list[dict], client: httpx.AsyncClient | None = None) -> None:
	url = f"{DISCORD_API_BASE}/guilds/{guild_id}/roles"
	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		response = await _request(client, "PATCH", url, headers=_headers(token), json=positions)
	response.raise_for_status()


def build_role_edit_payload(desired: dict, actual: dict) -> dict:
	payload: dict = {}
	if desired.get("name") != actual.get("name"):
		payload["name"] = desired.get("name")
	if desired.get("hoist", False) != actual.get("hoist", False):
		payload["hoist"] = desired.get("hoist", False)
	if desired.get("mentionable", False) != actual.get("mentionable", False):
		payload["mentionable"] = desired.get("mentionable", False)
	desired_permissions = int(desired.get("permissions", 0))
	if desired_permissions != int(actual.get("permissions", 0)):
		payload["permissions"] = str(desired_permissions)
	desired_color = _hex_color_to_int(str(desired.get("color", "#000000")))
	actual_color = _hex_color_to_int(str(actual.get("color", "#000000")))
	if desired_color != actual_color:
		payload["color"] = desired_color
	return payload


def build_role_create_payload(desired: dict) -> dict:
	return {
		"name": desired.get("name"),
		"hoist": desired.get("hoist", False),
		"mentionable": desired.get("mentionable", False),
		"permissions": str(int(desired.get("permissions", 0))),
		"color": _hex_color_to_int(str(desired.get("color", "#000000"))),
	}


async def fetch_all_guild_members(guild_id: str, token: str, client: httpx.AsyncClient | None = None) -> list[dict]:
	"""ギルドの全メンバーをページネーションで取得し、各メンバーのロールIDリストも返す。"""
	headers = {"Authorization": f"Bot {token}"}
	url = f"{DISCORD_API_BASE}/guilds/{guild_id}/members"
	members = []
	after = "0"
	async with _client_scope(client, DISCORD_MEMBER_FETCH_TIMEOUT) as client:
		while True:
			params = {"limit": 1000, "after": after}
			try:
				# 渡された client のタイムアウトに関わらず、メンバー一覧取得には長めのタイムアウトを使う
				resp = await _request(client, "GET", url, headers=headers, params=params, timeout=DISCORD_MEMBER_FETCH_TIMEOUT)
				resp.raise_for_status()
			except httpx.HTTPStatusError as e:
				if e.response.status_code == 404:
					raise Exception(f"Guild {guild_id} not found or bot not in guild (404). Check DISCORD_GUILD_ID and bot permissions.") from e
				elif e.response.status_code == 403:
					raise Exception(f"Bot lacks permission to read members in guild {guild_id} (403). Is 'Server Members Intent' enabled in Discord Developer Portal?") from e
				raise Exception(f"Discord API error {e.response.status_code}: {e}") from e

			batch = resp.json()
			if not batch:
				if after == "0":
					logger.warning("fetch_all_guild_members returned 0 members. Check intents and guild ID.")
				break
			for m in batch:
				user = m.get("user", {})
				members.append({
					"user_id": user["id"],
					"username": user.get("username", ""),
					"display_name": m.get("nick") or user.get("global_name") or user.get("username", ""),
					"avatar": user.get("avatar"),
					"role_ids": m.get("roles", []),
					"joined_at": m.get("joined_at"),
				})
			after = batch[-1]["user"]["id"]
			if len(batch) < 1000:
				break
	return members


async def add_role_to_member(
	guild_id: str,
	user_id: str,
	role_id: str,
	token: str,
	client: httpx.AsyncClient | None = None,
	wait_for_bucket_reset: bool = False,
) -> None:
	"""メンバーにロールを付与する。"""
	url = f"{DISCORD_API_BASE}/guilds/{guild_id}/members/{user_id}/roles/{role_id}"
	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		resp = await _request(client, "PUT", url, headers=_headers(token), wait_for_bucket_reset=wait_for_bucket_reset)
	resp.raise_for_status()


async def remove_role_from_member(
	guild_id: str,
	user_id: str,
	role_id: str,
	token: str,
	client: httpx.AsyncClient | None = None,
	wait_for_bucket_reset: bool = False,
) -> None:
	"""メンバーからロールを剥奪する。"""
	url = f"{DISCORD_API_BASE}/guilds/{guild_id}/members/{user_id}/roles/{role_id}"
	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		resp = await _request(client, "DELETE", url, headers=_headers(token), wait_for_bucket_reset=wait_for_bucket_reset)
	resp.raise_for_status()


async def set_member_roles(
	guild_id: str,
	user_id: str,
	role_ids: list[str],
	token: str,
	client: httpx.AsyncClient | None = None,
	wait_for_bucket_reset: bool = False,
) -> None:
	"""メンバーのロール一覧を一括設定する（PATCH /guilds/{guild_id}/members/{user_id}）。

	個別の PUT/DELETE を N 回呼ぶ代わりに、Discord の Modify Guild Member エンドポイントで
	ロール一覧を丸ごと 1 回の API 呼び出しで更新する。これによりレートリミットを大幅に回避できる。

	Args:
		guild_id: ギルド ID
		user_id:  対象メンバーの Discord ユーザー ID
		role_ids: 設定するロール ID の完全リスト（現在のロールは上書きされる）
		token:    Bot トークン
		client:   使い回す httpx.AsyncClient（省略時はこの呼び出しの間だけ生成する）
		wait_for_bucket_reset: バケットの残りが 0 のときにリセットまで待つか（_request を参照）

	Raises:
		DiscordAPIError: Discord が 200 / 204 以外を返した場合（status_code に HTTP ステータスを持つ）
	"""
	url = f"{DISCORD_API_BASE}/guilds/{guild_id}/members/{user_id}"
	payload = {"roles": role_ids}
	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		resp = await _request(client, "PATCH", url, headers=_headers(token), json=payload, wait_for_bucket_reset=wait_for_bucket_reset)

	if resp.status_code not in (200, 204):
		error_msg = f"Failed to set roles for member {user_id}: HTTP {resp.status_code}"
		try:
			error_details = resp.json()
			error_msg += f" - {error_details}"
		except Exception:
			error_msg += f" - {resp.text}"

		if resp.status_code == 403:
			error_msg += "\n[LIKELY CAUSES]\n"
			error_msg += "1. Bot lacks MANAGE_ROLES permission\n"
			error_msg += "2. Bot's role is lower in hierarchy than a target role\n"
			error_msg += "3. Attempting to set a managed role\n"
			error_msg += f"4. Payload sent: {payload}"

		raise DiscordAPIError(error_msg, resp.status_code)


async def fetch_guild_members_with_role(guild_id: str, role_id: str, token: str, client: httpx.AsyncClient | None = None) -> list[dict]:
	"""ギルド内の特定のロールを持つメンバーを取得"""
	headers = {"Authorization": f"Bot {token}"}
	url = f"{DISCORD_API_BASE}/guilds/{guild_id}/members"

	members = []
	after = "0"
	total_checked = 0

	try:
		async with _client_scope(client, DISCORD_MEMBER_FETCH_TIMEOUT) as client:
			while True:
				params = {"limit": 1000, "after": after}
				# 渡された client のタイムアウトに関わらず、メンバー一覧取得には長めのタイムアウトを使う
				response = await _request(client, "GET", url, headers=headers, params=params, timeout=DISCORD_MEMBER_FETCH_TIMEOUT)
				response.raise_for_status()

				batch = response.json()
				logger.debug("fetch_members: role_id=%s (type=%s), batch size=%d", role_id, type(role_id).__name__, len(batch))
				if not batch:
					break

				total_checked += len(batch)
				# ロールを持つメンバーをフィルタ
				for i, member in enumerate(batch):
					member_roles = member.get("roles", [])
					# Debug: first member only
					if i == 0:
						logger.debug("  first member roles: %s (types: %s)", member_roles, [type(r).__name__ for r in member_roles])
						logger.debug("  checking if %s in %s", role_id, member_roles)

					if str(role_id) in [str(r) for r in member_roles]:
						user = member.get("user", {})
						members.append({
							"user_id": user.get("id"),
							"username": user.get("username", ""),
							"discriminator": user.get("discriminator", "0"),
							"display_name": member.get("nick") or user.get("global_name") or user.get("username", ""),
							"avatar": user.get("avatar"),
						})

				logger.debug("fetch_members: found %d total so far (checked %d)", len(members), total_checked)
				after = batch[-1]["user"]["id"]
	except Exception as e:
		logger.exception("fetch_guild_members_with_role failed: %s", e)
		raise

	logger.debug("fetch_members: role_id=%s final count=%d", role_id, len(members))
	return members


async def fetch_guild_member(
	guild_id: str,
	user_id: str,
	token: str,
	client: httpx.AsyncClient | None = None,
	wait_for_bucket_reset: bool = False,
) -> dict | None:
	"""ギルド内の特定メンバーの情報を取得。

	Args:
		guild_id: Guild ID
		user_id: User ID (Discord ID)
		token: Bot token
		client: 使い回す httpx.AsyncClient（省略時はこの呼び出しの間だけ生成する）
		wait_for_bucket_reset: バケットの残りが 0 のときにリセットまで待つか（_request を参照）

	Returns:
		{"user_id": "...", "username": "...", "display_name": "...", ...} or None if not found
	"""
	headers = {"Authorization": f"Bot {token}"}
	url = f"{DISCORD_API_BASE}/guilds/{guild_id}/members/{user_id}"

	try:
		async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
			response = await _request(client, "GET", url, headers=headers, wait_for_bucket_reset=wait_for_bucket_reset)
			if response.status_code == 404:
				return None
			response.raise_for_status()
			member = response.json()
			return {
				"user_id": member["user"]["id"],
				"username": member["user"]["username"],
				"discriminator": member["user"].get("discriminator", "0"),
				"display_name": member.get("nick") or member["user"].get("global_name") or member["user"]["username"],
				"avatar": member["user"].get("avatar"),
				"role_ids": member.get("roles", []),
			}
	except httpx.HTTPStatusError as exc:
		# 例外のメッセージには Discord ID を含む URL が入るため、ステータスだけを出す
		logger.error("fetch_guild_member returned an HTTP error: status=%s", exc.response.status_code)
		raise
	except Exception as exc:
		logger.error("fetch_guild_member failed: %s", redact_snowflakes(exc))
		raise


async def fetch_bot_guild_member(
	guild_id: str,
	token: str,
	client: httpx.AsyncClient | None = None,
) -> dict | None:
	"""Bot 自身のギルドメンバー情報を取得する。"""
	headers = {"Authorization": f"Bot {token}"}
	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		bot_id = await _get_bot_user_id(client, token, headers)
		return await fetch_guild_member(guild_id, bot_id, token, client=client)


async def add_guild_member(
	guild_id: str,
	user_id: str,
	access_token: str,
	token: str,
	client: httpx.AsyncClient | None = None,
) -> None:
	"""本人が guilds.join を認可したアクセストークンで、サーバーに追加する（参加済みなら何も変わらない）。

	access_token が user_id の人のものでなければ、Discord が拒否する。
	"""
	url = f"{DISCORD_API_BASE}/guilds/{guild_id}/members/{user_id}"
	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		response = await _request(client, "PUT", url, headers=_headers(token), json={"access_token": access_token})
	response.raise_for_status()


async def create_channel_invite(
	channel_id: str,
	token: str,
	max_uses: int = 1,
	max_age_seconds: int = 604800,
	unique: bool = True,
	client: httpx.AsyncClient | None = None,
) -> dict:
	"""Create a Discord invite for a specific channel.

	Args:
		channel_id: Channel Snowflake ID
		token: Bot token
		max_uses: Maximum number of uses (1 => single-use)
		max_age_seconds: Expiration in seconds (604800 = 7 days)
		unique: Whether to create a unique invite even if similar exists
		client: 使い回す httpx.AsyncClient（省略時はこの呼び出しの間だけ生成する）

	Returns:
		Invite payload as returned by Discord API.
	"""
	url = f"{DISCORD_API_BASE}/channels/{channel_id}/invites"
	payload = {
		"max_uses": int(max_uses),
		"max_age": int(max_age_seconds),
		"unique": bool(unique),
		"temporary": False,
		# target_type/target_user can be omitted for a normal invite
	}
	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		response = await _request(client, "POST", url, headers=_headers(token), json=payload)
		response.raise_for_status()
		return response.json()


async def create_single_use_invite_url(token: str) -> str | None:
	"""DISCORD_INVITE_CHANNEL_ID のチャンネルへの、1 回限り・1 週間有効の招待 URL を作る。未設定・失敗なら None を返す。"""
	channel_id = os.getenv("DISCORD_INVITE_CHANNEL_ID")
	if not channel_id:
		return None
	try:
		invite = await create_channel_invite(channel_id, token, max_uses=1, max_age_seconds=7 * 24 * 60 * 60)
	except Exception as exc:
		logger.warning("Failed to create Discord channel invite: %s", exc, exc_info=True)
		return None
	code = invite.get("code") or invite.get("id")
	return f"https://discord.gg/{code}" if code else None


async def send_message_to_channel(
	channel_id: str,
	token: str,
	content: str | None = None,
	embed: dict | None = None,
	client: httpx.AsyncClient | None = None,
	*,
	silent: bool = False,
	mention_role_ids: list[str] | None = None,
	components: list[dict] | None = None,
	nonce: str | None = None,
) -> dict:
	"""チャンネルにメッセージを送信する

	Args:
		channel_id: チャンネル ID
		token: Bot トークン
		content: メッセージ本文（テキスト）
		embed: 埋め込みオブジェクト（Discord Embed形式）
		client: 使い回す httpx.AsyncClient（省略時はこの呼び出しの間だけ生成する）
		silent: True なら @silent と同じ扱いで送信する（プッシュ・デスクトップ通知を出さない）
		mention_role_ids: 指定すると、本文のメンションのうち、これらのロールだけを有効にする
		components: ボタンなど（Discord の Message Components 形式）
		nonce: 25 文字以内。同じ値で短時間に送り直しても、Discord は新しく投稿しない（enforce_nonce）

	Returns:
		送信されたメッセージのペイロード
	"""
	url = f"{DISCORD_API_BASE}/channels/{channel_id}/messages"
	payload: dict = {}

	if content:
		payload["content"] = content
	if embed:
		payload["embeds"] = [embed] if isinstance(embed, dict) else embed

	if not payload:
		raise ValueError("content or embed must be provided")

	if silent:
		payload["flags"] = MESSAGE_FLAG_SUPPRESS_NOTIFICATIONS
	if mention_role_ids is not None:
		payload["allowed_mentions"] = {"parse": [], "roles": mention_role_ids}
	if components:
		payload["components"] = components
	if nonce is not None:
		payload["nonce"] = nonce
		payload["enforce_nonce"] = True

	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		response = await _request(client, "POST", url, headers=_headers(token), json=payload)
		response.raise_for_status()
		return response.json()


async def fetch_bot_guilds(token: str, client: httpx.AsyncClient | None = None) -> list[dict]:
	"""Bot が参加しているギルド一覧を取得"""
	headers = {"Authorization": f"Bot {token}"}
	url = f"{DISCORD_API_BASE}/users/@me/guilds"
	async with _client_scope(client, DISCORD_API_TIMEOUT) as client:
		try:
			response = await _request(client, "GET", url, headers=headers)
			response.raise_for_status()
			guilds = response.json()
			return [
				{
					"guild_id": g["id"],
					"name": g["name"],
					"owner": g.get("owner", False),
					"permissions": g.get("permissions"),
				}
				for g in guilds
			]
		except httpx.HTTPStatusError as e:
			raise Exception(f"Failed to fetch bot guilds: {e.response.status_code} {e}") from e
