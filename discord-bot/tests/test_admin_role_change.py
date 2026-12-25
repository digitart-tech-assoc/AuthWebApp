"""admin ロールの変更・サーバーからの退出を Backend に通知することのテスト（#252）

- admin ロールが付いた・外れたときだけ通知する。ほかのロールや表示名の変更では通知しない
- サーバーを抜けた人は、admin ロールの有無によらず通知する
- 送るのは Discord ID と、退出の通知かどうかだけにする
- 通信エラー・タイムアウト・5xx のときだけ、間隔を空けて送り直す
- 通知に失敗しても例外を出さず、ログに残す（ユーザー名は出さない）
- 起動時・再接続時と定期的に、全員分の照合を頼む（#404）
"""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest import mock

import httpx

from app import main

GUILD_ID = "100000000000000001"
ADMIN_ROLE_ID = "200000000000000007"
ADMIN_ROLE_ID_2 = "200000000000000008"
OTHER_ROLE_ID = "200000000000000009"
MEMBER_ID = 300000000000000003
USERNAME = "test-username"


class _FakeMember:
	def __init__(self, *role_ids: str, guild_id: str = GUILD_ID) -> None:
		self.id = MEMBER_ID
		self.name = USERNAME
		self.guild = SimpleNamespace(id=int(guild_id))
		self.roles = [SimpleNamespace(id=int(role_id)) for role_id in role_ids]

	def __str__(self) -> str:
		return USERNAME


def _left(guild_id: str = GUILD_ID) -> SimpleNamespace:
	"""on_raw_member_remove の payload。キャッシュにいない人では user が User になり、ロールを持たない。"""
	return SimpleNamespace(guild_id=int(guild_id), user=SimpleNamespace(id=MEMBER_ID, name=USERNAME))


def _synced() -> httpx.Response:
	return httpx.Response(200, json={"ok": True, "discord_id": str(MEMBER_ID), "is_admin": False, "changed": True})


class AdminRoleChangeTest(unittest.TestCase):
	def _run(self, event, *args, backend=None, admin_role_ids: str = f"{ADMIN_ROLE_ID}, {ADMIN_ROLE_ID_2}"):
		"""イベントを処理し、Backend に送ったリクエストとログを返す。

		backend は応答、または送出する例外。リストで渡すと順に使い、最後のものを繰り返す。待った秒数は self.delays に入る。
		"""
		requests: list[httpx.Request] = []
		outcomes = backend if isinstance(backend, list) else [backend or _synced()]
		self.delays: list[float] = []

		def handle(request: httpx.Request) -> httpx.Response:
			outcome = outcomes[min(len(requests), len(outcomes) - 1)]
			requests.append(request)
			if isinstance(outcome, Exception):
				raise outcome
			return httpx.Response(outcome.status_code, content=outcome.content)

		async def sleep(seconds: float) -> None:
			self.delays.append(seconds)

		client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
		with mock.patch.multiple(
			main, DISCORD_GUILD_ID=GUILD_ID, ADMIN_ROLE_IDS=admin_role_ids, SHARED_SECRET="test-secret",
		), mock.patch.object(main.httpx, "AsyncClient", return_value=client), \
			mock.patch.object(main.asyncio, "sleep", sleep), \
			mock.patch.object(main, "logger") as logger:
			asyncio.run(event(*args))
		return requests, logger

	def test_notifies_when_admin_role_changes(self) -> None:
		cases = {
			"removed": (_FakeMember(OTHER_ROLE_ID, ADMIN_ROLE_ID), _FakeMember(OTHER_ROLE_ID)),
			"added": (_FakeMember(), _FakeMember(ADMIN_ROLE_ID_2)),
		}
		for name, (before, after) in cases.items():
			with self.subTest(name):
				requests, _ = self._run(main.on_member_update, before, after)

				self.assertEqual(len(requests), 1)
				self.assertEqual(requests[0].url.path, "/api/v1/members/internal/admin/sync")
				self.assertEqual(requests[0].headers["Authorization"], "Bearer test-secret")
				self.assertEqual(
					json.loads(requests[0].content), {"discord_id": str(MEMBER_ID), "left_guild": False},
				)

	def test_does_not_notify_other_changes(self) -> None:
		cases = {
			"other role": (_FakeMember(ADMIN_ROLE_ID), _FakeMember(ADMIN_ROLE_ID, OTHER_ROLE_ID)),
			"no role change": (_FakeMember(ADMIN_ROLE_ID), _FakeMember(ADMIN_ROLE_ID)),
			"other guild": (_FakeMember(ADMIN_ROLE_ID, guild_id="999"), _FakeMember(guild_id="999")),
		}
		for name, (before, after) in cases.items():
			with self.subTest(name):
				requests, _ = self._run(main.on_member_update, before, after)
				self.assertEqual(requests, [])

	def test_does_not_notify_when_admin_role_ids_are_not_configured(self) -> None:
		requests, _ = self._run(main.on_member_update, _FakeMember(ADMIN_ROLE_ID), _FakeMember(), admin_role_ids="")

		self.assertEqual(requests, [])

	def test_notifies_when_member_leaves(self) -> None:
		requests, _ = self._run(main.on_raw_member_remove, _left())

		self.assertEqual(
			[json.loads(r.content) for r in requests], [{"discord_id": str(MEMBER_ID), "left_guild": True}],
		)

	def test_leave_is_handled_only_by_raw_event(self) -> None:
		"""on_member_remove はキャッシュにいない人では呼ばれず、両方あるとキャッシュにいる人で二重に通知する。"""
		self.assertIs(main.bot.on_raw_member_remove, main.on_raw_member_remove)
		self.assertFalse(hasattr(main.bot, "on_member_remove"))

	def test_does_not_notify_leave_from_other_guild(self) -> None:
		requests, _ = self._run(main.on_raw_member_remove, _left(guild_id="999"))

		self.assertEqual(requests, [])

	def test_retries_transient_failures(self) -> None:
		cases = {
			"backend error": httpx.Response(502),
			"connection error": httpx.ConnectError("refused"),
			"timeout": httpx.ReadTimeout("timeout"),
		}
		for name, failure in cases.items():
			with self.subTest(name):
				requests, logger = self._run(main.on_raw_member_remove, _left(), backend=[failure, failure, _synced()])

				self.assertEqual(len(requests), 3)
				self.assertEqual(len({r.content for r in requests}), 1)
				self.assertEqual(self.delays, list(main.ADMIN_SYNC_RETRY_DELAYS_SECONDS[:2]))
				logger.error.assert_not_called()

	def test_gives_up_after_all_retries(self) -> None:
		requests, logger = self._run(main.on_raw_member_remove, _left(), backend=httpx.Response(503))

		self.assertEqual(len(requests), len(main.ADMIN_SYNC_RETRY_DELAYS_SECONDS) + 1)
		self.assertEqual(self.delays, list(main.ADMIN_SYNC_RETRY_DELAYS_SECONDS))
		logger.error.assert_called_once()

	def test_does_not_retry_configuration_errors(self) -> None:
		for status in (400, 401, 422):
			with self.subTest(status):
				requests, logger = self._run(main.on_raw_member_remove, _left(), backend=httpx.Response(status))

				self.assertEqual(len(requests), 1)
				self.assertEqual(self.delays, [])
				logger.error.assert_called_once()

	def test_failure_is_logged_without_username(self) -> None:
		cases = {
			"backend error": httpx.Response(502, json={"detail": "Failed to sync admin membership"}),
			"timeout": httpx.ReadTimeout("timeout"),
			"unexpected response": httpx.Response(200, content=b"not json"),
		}
		for name, backend in cases.items():
			with self.subTest(name):
				_, logger = self._run(main.on_raw_member_remove, _left(), backend=backend)

				logger.error.assert_called_once()
				for call in logger.error.call_args_list + logger.warning.call_args_list:
					self.assertIn(str(MEMBER_ID), call.args[0])
					self.assertNotIn(USERNAME, call.args[0])

	def test_reconcile_requests_all_admins(self) -> None:
		response = httpx.Response(200, json={"ok": True, "admin_roles_valid": True, "added": 0, "removed": 1})
		requests, logger = self._run(main.admin_reconcile, backend=response)

		self.assertEqual([r.url.path for r in requests], ["/api/v1/members/internal/admin/reconcile"])
		self.assertEqual(requests[0].headers["Authorization"], "Bearer test-secret")
		self.assertEqual(requests[0].content, b"")
		logger.error.assert_not_called()

	def test_reconcile_retries_and_never_raises(self) -> None:
		"""例外を出すと定期実行が止まる。"""
		for failure in (httpx.Response(502), httpx.ConnectError("refused")):
			with self.subTest(failure):
				requests, logger = self._run(main.admin_reconcile, backend=failure)
				self.assertEqual(len(requests), len(main.ADMIN_SYNC_RETRY_DELAYS_SECONDS) + 1)
				logger.error.assert_called_once()

	def test_reconcile_logs_wrong_configuration(self) -> None:
		response = httpx.Response(200, json={"ok": True, "admin_roles_valid": False, "added": 0, "removed": 0})
		_, logger = self._run(main.admin_reconcile, backend=response)

		logger.error.assert_called_once()

	def test_reconciles_on_ready(self) -> None:
		"""初回の on_ready で開始し、再接続時の on_ready では次の定期実行を待たずにやり直す。"""
		for running, expected in ((False, "start"), (True, "restart")):
			with self.subTest(expected), mock.patch.object(main, "daily_cleanup"), \
				mock.patch.object(main, "admin_reconcile") as loop:
				loop.is_running.return_value = running
				asyncio.run(main.on_ready())
				self.assertEqual([c[0] for c in loop.method_calls], ["is_running", expected])

	def test_reconcile_runs_immediately_and_after_restart(self) -> None:
		"""discord.py のループは、開始とやり直しの直後に 1 回実行する。"""
		calls: list[str] = []

		async def post(action, *_args):
			calls.append(action)
			return None

		async def scenario() -> None:
			main.admin_reconcile.start()
			await asyncio.sleep(0.05)
			self.assertEqual(len(calls), 1)
			main.admin_reconcile.restart()
			await asyncio.sleep(0.05)
			main.admin_reconcile.cancel()

		with mock.patch.multiple(main, DISCORD_GUILD_ID=GUILD_ID, SHARED_SECRET="test-secret", _post_admin_sync=post):
			asyncio.run(scenario())
		self.assertEqual(calls, ["reconcile", "reconcile"])


if __name__ == "__main__":
	unittest.main()
