"""役割: 新規ロールの作成を Discord のチャンネルに知らせる

文面は app/core/constants.py の ROLE_CREATED_MESSAGE で定義する。
"""

from __future__ import annotations

import logging
import os

from app.core.constants import ROLE_CREATED_MESSAGE
from app.core.errors import describe_exception
from app.services.discord_client import send_message_to_channel

logger = logging.getLogger(__name__)

# 未設定なら通知しない（開発環境から誤って投稿しないよう、既定値は持たない）
DISCORD_SYSTEM_MEMBER_CHANNEL_ID = os.getenv("DISCORD_SYSTEM_MEMBER_CHANNEL_ID", "").strip()
# 1 通に並べるロールの数。Discord の本文の上限（2000 文字）を超えないように分ける
MAX_ROLES_PER_MESSAGE = 50


async def notify_roles_created(role_ids: list[str], token: str) -> None:
	"""作成したロールをメンションしたメッセージを、@silent で投稿する。

	通知はロール作成の付随処理のため、失敗してもログに残すだけで、例外は送出しない。
	"""
	if not DISCORD_SYSTEM_MEMBER_CHANNEL_ID:
		return
	for start in range(0, len(role_ids), MAX_ROLES_PER_MESSAGE):
		chunk = role_ids[start:start + MAX_ROLES_PER_MESSAGE]
		try:
			await send_message_to_channel(
				DISCORD_SYSTEM_MEMBER_CHANNEL_ID,
				token,
				content=ROLE_CREATED_MESSAGE.format(roles=" ".join(f"<@&{role_id}>" for role_id in chunk)),
				silent=True,
				mention_role_ids=chunk,
			)
		except Exception as exc:
			logger.warning("Failed to notify created roles %s (%s)", chunk, describe_exception(exc))
