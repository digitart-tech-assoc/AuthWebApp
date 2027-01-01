"""進級・卒業の確認の回答ボタンのテスト（#355）"""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest import mock

import discord
import httpx

from app import main, year_end

USER_ID = 300000000000000003
USERNAME = "test-username"
GUILD_ID = 100000000000000001
OTHER_GUILD_ID = 100000000000000002


class YearEndButtonTest(unittest.TestCase):
	def _press(
		self, custom_id="year_end:2026:graduate", backend=None, type_=discord.InteractionType.component,
		guild_id=GUILD_ID, configured_guild_id=str(GUILD_ID),
	):
		requests: list[httpx.Request] = []

		def handle(request: httpx.Request) -> httpx.Response:
			requests.append(request)
			if isinstance(backend, Exception):
				raise backend
			return backend or httpx.Response(200, json={"ok": True})

		interaction = SimpleNamespace(
			type=type_,
			guild_id=guild_id,
			data={"custom_id": custom_id},
			user=SimpleNamespace(id=USER_ID, name=USERNAME),
			response=SimpleNamespace(defer=mock.AsyncMock()),
			followup=SimpleNamespace(send=mock.AsyncMock()),
		)
		client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
		with (
			mock.patch.object(year_end.httpx, "AsyncClient", return_value=client),
			mock.patch.object(main, "DISCORD_GUILD_ID", configured_guild_id),
		):
			asyncio.run(main.on_interaction(interaction))
		return interaction, requests

	def _reply(self, interaction) -> str:
		interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
		interaction.followup.send.assert_awaited_once_with(mock.ANY, ephemeral=True)
		return interaction.followup.send.await_args.args[0]

	def test_saves_answer_and_replies_only_to_the_user(self) -> None:
		for answer, text in year_end.SAVED_MESSAGES.items():
			with self.subTest(answer):
				interaction, requests = self._press(f"year_end:2026:{answer}")
				self.assertEqual(
					json.loads(requests[0].content),
					{"fiscal_year": 2026, "discord_id": str(USER_ID), "answer": answer},
				)
				self.assertIn(text, self._reply(interaction))

	def test_tells_why_the_answer_is_rejected(self) -> None:
		for code, text in year_end.REJECTED_MESSAGES.items():
			with self.subTest(code):
				interaction, _ = self._press(backend=httpx.Response(409, json={"detail": {"code": code}}))
				self.assertEqual(self._reply(interaction), text)

	def test_backend_failure_is_told_without_logging_the_user(self) -> None:
		for backend in (httpx.Response(500), httpx.ConnectError("down")):
			with self.subTest(backend), self.assertLogs(year_end.logger, level="INFO") as logs:
				interaction, _ = self._press(backend=backend)
				self.assertEqual(self._reply(interaction), year_end.FAILED_MESSAGE)
				self.assertNotIn(USERNAME, "\n".join(logs.output))

	def test_ignores_other_interactions(self) -> None:
		for args in (
			{"custom_id": "other:2026:graduate"},
			{"custom_id": "year_end:2026:leave"},
			{"type_": discord.InteractionType.application_command},
		):
			with self.subTest(args):
				interaction, requests = self._press(**args)
				self.assertEqual(requests, [])
				interaction.response.defer.assert_not_awaited()

	def test_ignores_buttons_of_other_guilds(self) -> None:
		"""同じ Bot を使う別のサーバーのボタンには、応答も保存もしない（#461）"""
		for args in (
			{"guild_id": OTHER_GUILD_ID},
			{"guild_id": None},  # DM
			{"configured_guild_id": ""},
		):
			with self.subTest(args):
				interaction, requests = self._press(**args)
				self.assertEqual(requests, [])
				interaction.response.defer.assert_not_awaited()
				interaction.followup.send.assert_not_awaited()


if __name__ == "__main__":
	unittest.main()
