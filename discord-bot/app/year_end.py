"""役割: 進級・卒業の確認の回答ボタンの処理（#355）

ボタンは Backend（app/services/year_end_posts.py）が投稿する。custom_id は「year_end:年度:回答」。
対象者かどうかと締め切りは Backend が判断し、結果を本人にだけ見える返信で伝える。
"""

from __future__ import annotations

import logging
import os
import re

import discord
import httpx

logger = logging.getLogger(__name__)

BACKEND_URL = os.getenv("BACKEND_URL", "http://backend:8000")
SHARED_SECRET = os.getenv("SHARED_SECRET", "")

CUSTOM_ID_PATTERN = re.compile(r"year_end:(\d{4}):(graduate|graduate_school|other)")

SAVED_MESSAGES = {
	"graduate": "「卒業して抜ける」で受け付けました。",
	"graduate_school": "「本学の大学院に進学」で受け付けました。4 月に新しい学生番号が決まったら、プロフィールの画面で登録してください。",
	"other": "「その他」で受け付けました。運営が確認のため連絡することがあります。",
}
CHANGE_NOTE = "\n締め切りまでは、ボタンを押し直すと変更できます。"
REJECTED_MESSAGES = {
	"closed": "回答の受付は終了しています。変更がある場合は、運営に連絡してください。",
	"not_target": (
		"この回答は、学部 4 年・修士 2 年の会員が対象です。"
		"対象のはずなのに表示された場合は、運営に連絡してください。"
	),
}
FAILED_MESSAGE = "回答を保存できませんでした。時間をおいて、もう一度押してください。"


async def handle_year_end_button(interaction: discord.Interaction) -> None:
	"""回答ボタンなら回答を保存して返信する。ほかの操作には何もしない。"""
	if interaction.type is not discord.InteractionType.component:
		return
	matched = CUSTOM_ID_PATTERN.fullmatch(str((interaction.data or {}).get("custom_id", "")))
	if matched is None:
		return
	# 応答の期限（3 秒）に間に合うよう、先に受け付けたことを返す
	await interaction.response.defer(ephemeral=True, thinking=True)
	message = await _save_answer(int(matched[1]), interaction.user.id, matched[2])
	await interaction.followup.send(message, ephemeral=True)


async def _save_answer(fiscal_year: int, discord_id: int, answer: str) -> str:
	"""Backend に回答を保存し、本人への返信の文を返す。"""
	try:
		async with httpx.AsyncClient(timeout=10.0) as client:
			response = await client.post(
				f"{BACKEND_URL}/api/v1/year-end/internal/answer",
				json={"fiscal_year": fiscal_year, "discord_id": str(discord_id), "answer": answer},
				headers={"Authorization": f"Bearer {SHARED_SECRET}"},
			)
		if response.status_code == 200:
			return SAVED_MESSAGES[answer] + CHANGE_NOTE
		if response.status_code == 409:
			return REJECTED_MESSAGES.get(response.json()["detail"]["code"], FAILED_MESSAGE)
		logger.error("Failed to save a year-end answer: %s", response.status_code)
	except Exception as e:
		logger.error("Failed to save a year-end answer: %s", type(e).__name__)
	return FAILED_MESSAGE
