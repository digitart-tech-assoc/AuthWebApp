"""監査ログの送信の再送のテスト（#229）

- 通信エラーと 5xx のときは、同じ request_id で送り直す
- 設定の誤り（4xx）は送り直さない
"""

import asyncio
import json
import unittest
from unittest import mock

import httpx

from app.services import role_audit

CHANGES = [{"discord_id": "1", "added": ["11"], "removed": []}]


class RecordRoleChangesTest(unittest.TestCase):
	def _record(self, responses: list, request_id: str | None = None) -> list[dict]:
		"""responses を順に返して（例外なら送出して）記録し、送った内容の一覧を返す。"""
		sent: list[dict] = []
		remaining = list(responses)

		def handle(request: httpx.Request) -> httpx.Response:
			sent.append(json.loads(request.content))
			response = remaining.pop(0)
			if isinstance(response, Exception):
				raise response
			return httpx.Response(response)

		async def run() -> None:
			await role_audit.record_role_changes(role_audit.OP_RECONCILE, CHANGES, request_id)
			# 呼び出し元を待たせないよう、送り直しは裏で行う
			self.assertEqual(len(sent), 1)
			await asyncio.gather(*role_audit._retry_tasks)

		real_client = httpx.AsyncClient
		with mock.patch.object(role_audit, "RETRY_DELAYS_SECONDS", (0.0, 0.0, 0.0)), mock.patch.object(
			role_audit.httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(handle), **kw),
		):
			asyncio.run(run())
		self.assertEqual(role_audit._retry_tasks, set())
		return sent

	def test_retries_with_same_request_id(self) -> None:
		with self.assertLogs(role_audit.logger, level="WARNING") as logs:
			sent = self._record([httpx.ConnectError("x"), 503, 200])

		self.assertEqual(len(sent), 3)
		self.assertTrue(sent[0]["request_id"])
		self.assertEqual(sent, [sent[0]] * 3)
		self.assertNotIn("ERROR", "".join(logs.output))

	def test_gives_up_after_all_retries(self) -> None:
		with self.assertLogs(role_audit.logger, level="ERROR"):
			self.assertEqual(len(self._record([500] * 4)), 4)

	def test_client_error_is_not_retried(self) -> None:
		with self.assertLogs(role_audit.logger, level="ERROR"):
			self.assertEqual(len(self._record([422])), 1)

	def test_request_id_of_push_is_kept(self) -> None:
		self.assertEqual(self._record([200], "req-push")[0]["request_id"], "req-push")


if __name__ == "__main__":
	unittest.main()
