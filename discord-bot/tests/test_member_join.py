"""サーバー参加時に、会員種別に合うロールを付けることのテスト（#342・#383）

- 先に Backend に登録し、応答の会員種別で付けるロールを決める
- 登録済みのサブアカウントには、pre-member ではなく sub垢 ロールを付ける
- 再参加した会員には会員ロール、OB/OG には OB/OG ロールを付け、pre-member ロールは付けない
- Backend に確認できなかったときは、これまでどおり pre-member ロールを付ける
"""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest import mock

import httpx

from app import main
from app.services import role_audit

GUILD_ID = "100000000000000001"
PRE_ROLE_ID = "200000000000000002"
MEMBER_ROLE_ID = "200000000000000005"
MEMBER_ROLE_ID_2 = "200000000000000006"
OBOG_ROLE_ID = "200000000000000007"
SUB_ROLE_ID = "200000000000000003"
SUB_ROLE_ID_2 = "200000000000000004"
MEMBER_ID = 300000000000000003


class _FakeMember:
	def __init__(self, events: list[str], missing_role_ids: tuple[str, ...], current_role_ids: tuple[str, ...]) -> None:
		self.id = MEMBER_ID
		self.roles = [SimpleNamespace(id=int(role_id)) for role_id in current_role_ids]
		self.assigned: list[str] = []
		self.failing_role_ids: tuple[str, ...] = ()
		self._events = events
		self.guild = SimpleNamespace(
			id=int(GUILD_ID),
			get_role=lambda role_id: None if str(role_id) in missing_role_ids else SimpleNamespace(id=role_id),
		)

	async def add_roles(self, *roles) -> None:
		self._events.append("add_roles")
		if any(str(role.id) in self.failing_role_ids for role in roles):
			raise RuntimeError("403 Forbidden")
		self.assigned.extend(str(role.id) for role in roles)


def _registered(membership_type: str | None) -> httpx.Response:
	result = {"discord_id": str(MEMBER_ID), "created": membership_type == "pre_member"}
	if membership_type is not None:
		result["membership_type"] = membership_type
	return httpx.Response(200, json={"ok": True, "result": result})


class OnMemberJoinTest(unittest.TestCase):
	def _join(
		self,
		backend,
		sub_role_ids: str = SUB_ROLE_ID,
		member_role_ids: str = MEMBER_ROLE_ID,
		missing_role_ids: tuple[str, ...] = (),
		current_role_ids: tuple[str, ...] = (),
		audit_status: int = 200,
		failing_role_ids: tuple[str, ...] = (),
	):
		"""参加を処理し、付けたロール・処理の順序・ログを返す。backend は Backend の応答、または送出する例外。

		監査ログとして送った内容は self.audits に入れる。
		"""
		events: list[str] = []
		self.audits: list[dict] = []

		def handle(request: httpx.Request) -> httpx.Response:
			if request.url.path.endswith("/role-audit-logs"):
				self.audits.append(json.loads(request.content))
				return httpx.Response(audit_status)
			events.append("register")
			if isinstance(backend, Exception):
				raise backend
			return backend

		real_client = httpx.AsyncClient
		member = _FakeMember(events, missing_role_ids, current_role_ids)
		member.failing_role_ids = failing_role_ids

		async def run() -> None:
			await main.on_member_join(member)
			await asyncio.gather(*role_audit._send_tasks)

		with mock.patch.multiple(
			main, DISCORD_GUILD_ID=GUILD_ID, PRE_MEMBER_ROLE_ID=PRE_ROLE_ID,
			SUB_USER_ROLE_IDS=sub_role_ids, MEMBER_ROLE_IDS=member_role_ids, OBOG_ROLE_IDS=OBOG_ROLE_ID,
		), mock.patch.object(main.httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(handle), **kw)), \
			mock.patch.object(role_audit, "RETRY_DELAYS_SECONDS", ()), self.assertLogs(main.logger, level="INFO") as logs:
			asyncio.run(run())
		return member.assigned, events, "\n".join(logs.output)

	def test_new_member_gets_pre_member_role_after_registration(self) -> None:
		assigned, events, output = self._join(_registered("pre_member"))

		self.assertEqual(assigned, [PRE_ROLE_ID])
		self.assertEqual(events, ["register", "add_roles"])
		self.assertIn(f"Registered {MEMBER_ID}", output)

	def test_former_account_gets_no_role(self) -> None:
		"""別のアカウントに統合した前のアカウントが戻ってきても、ロールを付けない（#429）"""
		assigned, events, output = self._join(_registered("former"))

		self.assertEqual(assigned, [])
		self.assertEqual(events, ["register"])
		self.assertNotIn(f"Registered {MEMBER_ID}", output)

	def test_sub_user_gets_only_sub_user_roles(self) -> None:
		assigned, _, output = self._join(_registered("sub_user"), sub_role_ids=f"{SUB_ROLE_ID}, {SUB_ROLE_ID_2}")

		self.assertEqual(assigned, [SUB_ROLE_ID, SUB_ROLE_ID_2])
		self.assertNotIn(f"Registered {MEMBER_ID}", output)

	def test_sub_user_without_configured_role_gets_no_role(self) -> None:
		assigned, _, output = self._join(_registered("sub_user"), sub_role_ids="")

		self.assertEqual(assigned, [])
		self.assertIn("sub-user role IDs are not configured", output)

	def test_sub_user_role_missing_in_guild_is_logged(self) -> None:
		assigned, _, output = self._join(_registered("sub_user"), missing_role_ids=(SUB_ROLE_ID,))

		self.assertEqual(assigned, [])
		self.assertIn(f"sub-user role {SUB_ROLE_ID} not found", output)

	def test_rejoined_member_gets_only_member_roles(self) -> None:
		assigned, events, output = self._join(
			_registered("member"), member_role_ids=f"{MEMBER_ROLE_ID}, {MEMBER_ROLE_ID_2}",
		)

		self.assertEqual(assigned, [MEMBER_ROLE_ID, MEMBER_ROLE_ID_2])
		self.assertEqual(events, ["register", "add_roles", "add_roles"])
		self.assertNotIn(f"Registered {MEMBER_ID}", output)

	def test_rejoined_obog_gets_only_obog_role(self) -> None:
		assigned, _, output = self._join(_registered("obog"))

		self.assertEqual(assigned, [OBOG_ROLE_ID])
		self.assertNotIn(f"Registered {MEMBER_ID}", output)

	def test_rejoined_member_without_configured_role_gets_no_role(self) -> None:
		assigned, _, output = self._join(_registered("member"), member_role_ids="")

		self.assertEqual(assigned, [])
		self.assertIn("member role IDs are not configured", output)

	def test_member_role_missing_in_guild_does_not_block_other_roles(self) -> None:
		assigned, _, output = self._join(
			_registered("member"),
			member_role_ids=f"{MEMBER_ROLE_ID},{MEMBER_ROLE_ID_2}",
			missing_role_ids=(MEMBER_ROLE_ID,),
		)

		self.assertEqual(assigned, [MEMBER_ROLE_ID_2])
		self.assertIn(f"member role {MEMBER_ROLE_ID} not found", output)

	def test_only_newly_added_roles_are_recorded(self) -> None:
		self._join(
			_registered("member"), member_role_ids=f"{MEMBER_ROLE_ID},{MEMBER_ROLE_ID_2}", current_role_ids=(MEMBER_ROLE_ID,),
		)

		# 送り直しても二重に記録されないよう、request_id を付ける
		self.assertTrue(self.audits[0].pop("request_id"))
		self.assertEqual(self.audits, [{
			"operation": "bot_member_join",
			"changes": [{"discord_id": str(MEMBER_ID), "added": [MEMBER_ROLE_ID_2], "removed": []}],
		}])

	def test_added_roles_are_recorded_when_another_role_fails(self) -> None:
		for failing, added in ((MEMBER_ROLE_ID_2, MEMBER_ROLE_ID), (MEMBER_ROLE_ID, MEMBER_ROLE_ID_2)):
			with self.subTest(failing=failing):
				assigned, _, output = self._join(
					_registered("member"), member_role_ids=f"{MEMBER_ROLE_ID},{MEMBER_ROLE_ID_2}", failing_role_ids=(failing,),
				)

				self.assertEqual(assigned, [added])
				self.assertEqual([a["changes"][0]["added"] for a in self.audits], [[added]])
				self.assertIn(f"Failed to assign member role {failing} to {MEMBER_ID}", output)

	def _join_during_reconcile(self, held_seconds: float, timeout: float):
		"""reconcile がロックを held_seconds だけ持つ間に参加させ、(付けたロール, 記録, 付け終わったときに reconcile が続いているか) を返す。

		待っている間に、本会員になり、MEMBER_ROLE_ID が付いた場合を再現する。
		"""
		events: list[str] = []
		member = _FakeMember(events, (), ())
		latest = _FakeMember(events, (), (MEMBER_ROLE_ID,))
		member.guild.fetch_member = mock.AsyncMock(return_value=latest)
		record = mock.Mock()
		lock = asyncio.Lock()  # 待ちが起きたロックは、ほかのテストのイベントループでは使えない
		state = {"type": "pre_member"}

		async def reconcile() -> None:
			async with lock:
				await asyncio.sleep(0.01)
				state["type"] = "member"
				await asyncio.sleep(held_seconds)

		async def run() -> bool:
			running = asyncio.create_task(reconcile())
			await asyncio.sleep(0)
			await main.on_member_join(member)
			still_running = not running.done()
			await running
			return still_running

		async def register(discord_id: int) -> str:
			return state["type"]

		with mock.patch.multiple(
			main, DISCORD_GUILD_ID=GUILD_ID, PRE_MEMBER_ROLE_ID=PRE_ROLE_ID, MEMBER_ROLE_IDS=f"{MEMBER_ROLE_ID},{MEMBER_ROLE_ID_2}",
			record_role_changes=record, ROLE_CHANGE_LOCK=lock, JOIN_LOCK_TIMEOUT_SECONDS=timeout, _register_pre_member=register,
		):
			still_running = asyncio.run(run())
		self.assertFalse(lock.locked())
		return latest.assigned, record, still_running

	def test_join_waits_for_running_reconcile(self) -> None:
		"""種別は待った後に確認し、待っている間に付いたロールは記録しない。"""
		assigned, record, still_running = self._join_during_reconcile(held_seconds=0.02, timeout=5.0)

		self.assertFalse(still_running)
		self.assertEqual(assigned, [MEMBER_ROLE_ID, MEMBER_ROLE_ID_2])
		self.assertEqual(record.call_args.args[1][0]["added"], [MEMBER_ROLE_ID_2])

	def test_join_does_not_wait_for_long_reconcile(self) -> None:
		assigned, record, still_running = self._join_during_reconcile(held_seconds=0.5, timeout=0.05)

		self.assertTrue(still_running)
		self.assertEqual(assigned, [MEMBER_ROLE_ID, MEMBER_ROLE_ID_2])
		self.assertEqual(record.call_args.args[1][0]["added"], [MEMBER_ROLE_ID_2])

	def test_nothing_is_recorded_when_roles_already_exist(self) -> None:
		self._join(_registered("pre_member"), current_role_ids=(PRE_ROLE_ID,))

		self.assertEqual(self.audits, [])

	def test_failure_to_record_keeps_roles(self) -> None:
		with self.assertLogs("app.services.role_audit", level="WARNING"):
			assigned, _, _ = self._join(_registered("pre_member"), audit_status=500)

		self.assertEqual(assigned, [PRE_ROLE_ID])

	def test_falls_back_to_pre_member_role_when_type_is_unknown(self) -> None:
		cases = {
			"backend error": httpx.Response(400, json={"detail": "Failed to register pre-member"}),
			"timeout": httpx.ConnectTimeout("timeout"),
			"response without membership_type": _registered(None),
		}
		for name, backend in cases.items():
			with self.subTest(name):
				assigned, _, _ = self._join(backend)
				self.assertEqual(assigned, [PRE_ROLE_ID])


if __name__ == "__main__":
	unittest.main()
