"""役割: 進級・卒業の確認のお知らせと、回答ボタンを Discord に投稿する（#355）

投稿は Backend が行い、ボタンが押されたときの応答は Bot（discord-bot/app/year_end.py）が行う。
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import date
from typing import NamedTuple

from app.core.config import MembershipType
from app.core.errors import describe_exception
from app.core.exceptions import YearEndError
from app.core.membership_roles import membership_role_ids
from app.db import year_end_repository
from app.services.discord_client import send_message_to_channel

logger = logging.getLogger(__name__)

# ボタンの custom_id は「接頭辞:年度:回答」。変えるときは Bot 側も直す
BUTTON_PREFIX = "year_end"
# 回答 -> ボタンの文言（並びは表示順）
BUTTONS = (("graduate", "卒業して抜ける"), ("graduate_school", "本学の大学院に進学"), ("other", "その他"))
_BUTTON_STYLE_SECONDARY = 2


class PostSettings(NamedTuple):
	channel_id: str
	token: str
	member_role_ids: list[str]
	graduating_role_ids: list[str]


def load_settings() -> PostSettings:
	"""投稿に必要な設定と、DB の学年ロールを読む。足りなければ YearEndError。"""
	settings = PostSettings(
		os.getenv("DISCORD_ANNOUNCEMENT_CHANNEL_ID", "").strip(),
		os.getenv("DISCORD_TOKEN") or os.getenv("DISCORD_BOT_TOKEN") or "",
		sorted(membership_role_ids()[MembershipType.MEMBER]),
		year_end_repository.fetch_graduating_role_ids(),
	)
	if not all(settings):
		raise YearEndError("discord_not_configured")
	return settings


def _mentions(role_ids: list[str]) -> str:
	return " ".join(f"<@&{role_id}>" for role_id in role_ids)


def _day(value: date) -> str:
	return f"{value.month} 月 {value.day} 日"


def _site_url(path: str) -> str:
	"""画面の URL。FRONTEND_ORIGIN はカンマ区切りで複数書けるため、先頭を使う。"""
	origin = os.getenv("FRONTEND_ORIGIN", "").split(",")[0].strip().rstrip("/") or "http://localhost:5173"
	return f"{origin}{path}"


def notice_content(fiscal_year: int, closes_on: date, role_ids: list[str]) -> str:
	return (
		f"{_mentions(role_ids)}\n"
		f"**{fiscal_year}年度 進級・卒業の確認**\n"
		f"年度末の確認を {_day(closes_on)} まで受け付けます。\n"
		"- 学部 4 年・修士 2 年の方は、この後の投稿のボタンから回答してください。\n"
		"- ほかの学年で進級する方は、何もする必要はありません。\n"
		"- 留年・休学・退学・転出の予定がある方は、次のページから届け出てください。\n"
		f"{_site_url('/year-end')}"
	)


def question_content(closes_on: date, role_ids: list[str]) -> str:
	return (
		f"{_mentions(role_ids)}\n"
		"学部 4 年・修士 2 年の方は、4 月からの予定を下のボタンから選んでください。\n"
		f"締め切りは {_day(closes_on)} です。回答は本人にだけ表示され、締め切りまで選び直せます。"
	)


def answer_buttons(fiscal_year: int) -> list[dict]:
	return [{
		"type": 1,
		"components": [
			{"type": 2, "style": _BUTTON_STYLE_SECONDARY, "label": label, "custom_id": f"{BUTTON_PREFIX}:{fiscal_year}:{answer}"}
			for answer, label in BUTTONS
		],
	}]


async def post_round(fiscal_year: int, settings: PostSettings) -> None:
	"""まだ投稿していないお知らせと回答ボタンを投稿する。

	1 通ごとに投稿済みとして保存するため、途中で失敗しても、呼び直すと残りだけを投稿する。
	応答を受け取れずに失敗した場合に備え、同じ nonce を付けて Discord 側でも短時間の二重投稿を防ぐ。
	"""
	claimed = await asyncio.to_thread(year_end_repository.claim_posting, fiscal_year)
	try:
		if claimed["notice_message_id"] is None:
			message = await send_message_to_channel(
				settings.channel_id,
				settings.token,
				content=notice_content(fiscal_year, claimed["closes_on"], settings.member_role_ids),
				mention_role_ids=settings.member_role_ids,
				nonce=f"year-end-{fiscal_year}-notice",
			)
			await asyncio.to_thread(year_end_repository.save_posted, fiscal_year, "notice", message["id"])
		if claimed["question_message_id"] is None:
			message = await send_message_to_channel(
				settings.channel_id,
				settings.token,
				content=question_content(claimed["closes_on"], settings.graduating_role_ids),
				mention_role_ids=settings.graduating_role_ids,
				components=answer_buttons(fiscal_year),
				nonce=f"year-end-{fiscal_year}-ask",
			)
			await asyncio.to_thread(year_end_repository.save_posted, fiscal_year, "question", message["id"])
	finally:
		await asyncio.to_thread(year_end_repository.release_posting, fiscal_year)


async def notify_leave() -> None:
	"""退学・転出の届け出があったことを、admin 向けのチャンネルに知らせる（#357）。

	だれが届け出たかは個人情報のため書かず、管理者の画面で確認してもらう。
	届け出は保存済みのため、失敗してもログに残すだけで、例外は送出しない。
	"""
	channel_id = os.getenv("DISCORD_SYSTEM_ADMIN_CHANNEL_ID", "").strip()
	token = os.getenv("DISCORD_TOKEN") or os.getenv("DISCORD_BOT_TOKEN")
	if not channel_id or not token:
		logger.warning("Leave notice is not posted because DISCORD_SYSTEM_ADMIN_CHANNEL_ID or DISCORD_TOKEN is not set")
		return
	try:
		await send_message_to_channel(
			channel_id,
			token,
			content=f"退学・転出の届け出がありました。会員管理で確認してください。\n{_site_url('/members')}",
		)
	except Exception as exc:
		logger.warning("Failed to notify a leave notice (%s)", describe_exception(exc))
