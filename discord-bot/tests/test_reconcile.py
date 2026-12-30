"""run_reconcile のロール付与のテスト（#184）

- sub_user_list のユーザーに sub垢 ロール（SUB_USER_ROLE_IDS）を付与する
- sub_user_list にいないユーザーには sub垢 ロールを付与しない
- SUB_USER_ROLE_IDS が未設定なら sub垢 ロールは付与しない
- リストにいないユーザーからロールを外さない
- sub_user_list のユーザーには member ロールを付与しない（#251）
- 変更が必要な人にだけ送り、実際に変わったものだけを記録する（#229）
"""

import asyncio
import json
import unittest
from unittest import mock

import httpx

from app.services import reconcile, role_audit

GUILD_ID = "guild"
MEMBER_ROLE = "role-member"
PRE_ROLE = "role-pre"
SUB_ROLE = "role-sub"

LISTS = {
	"member_list": [{"discord_id": "user-member"}, {"discord_id": "user-both"}],
	"sub_user_list": [{"discord_id": "user-sub"}, {"discord_id": "user-both"}],
	# user-sub-pre は sub_user と pre_member の両方の行を持つ（pre-member ロールは付けない）
	"pre_member_list": [{"discord_id": "user-pre"}, {"discord_id": "user-sub-pre"}],
}
LISTS["sub_user_list"].append({"discord_id": "user-sub-pre"})


# 変更前の Discord のロール。member・sub_user には外す対象の pre-member ロールだけが付いている
CURRENT_ROLES = {
	"user-member": [PRE_ROLE], "user-sub": [PRE_ROLE], "user-both": [PRE_ROLE], "user-sub-pre": [PRE_ROLE], "user-pre": [],
}


def _run(
	sub_user_role_ids: str, current_roles: dict | None = CURRENT_ROLES, audits: list | None = None,
	failing: tuple[str, ...] = (), audit_status: int = 200, rate_limits: list[dict] | None = None, concurrency: int = 1,
	audit_gate: list[int] | None = None,
) -> tuple[dict, list[tuple[str, str, str]]]:
	"""Backend と Discord を MockTransport で置き換えて run_reconcile を実行し、(結果, ロール操作の一覧) を返す。

	current_roles が None なら現在のロールの取得に失敗させる。failing のユーザーのロール操作は 403 にする。
	監査ログとして送った内容は audits に入れる。rate_limits は、現在のロールの取得に先に返す 429 の本文。
	concurrency を増やすと同時に実行し、最初の結果を返す。付け外しは次の取得に反映する。
	audit_gate を渡すと、run_reconcile が終わるまで記録の API に応答させず、終わった時点で応答済みの件数を入れる。
	"""
	rate_limits = list(rate_limits or [])
	state = {u: list(r) for u, r in (current_roles or {}).items()}
	operations: list[tuple[str, str, str]] = []
	finished = asyncio.Event()
	responded: list[int] = []

	async def handler(request: httpx.Request) -> httpx.Response:
		await asyncio.sleep(0)  # 同時に実行したときに、処理が交互に進むようにする
		if request.url.path == "/api/v1/members/internal/lists":
			return httpx.Response(200, json={"data": LISTS})
		if request.url.path == "/api/v1/members/internal/role-audit-logs":
			if audits is not None:
				audits.append(json.loads(request.content))
			if audit_gate is not None:
				await finished.wait()
			responded.append(audit_status)
			return httpx.Response(audit_status)
		if request.url.path == f"/api/v10/guilds/{GUILD_ID}/members":
			if current_roles is None:
				return httpx.Response(403)
			if rate_limits:
				return httpx.Response(429, json=rate_limits.pop(0))
			return httpx.Response(200, json=[{"user": {"id": u}, "roles": r} for u, r in state.items()])
		# /api/v10/guilds/{guild_id}/members/{user_id}/roles/{role_id}
		parts = request.url.path.split("/")
		operations.append((request.method, parts[-3], parts[-1]))
		if parts[-3] in failing:
			return httpx.Response(403)
		roles = state.setdefault(parts[-3], [])
		if request.method == "PUT" and parts[-1] not in roles:
			roles.append(parts[-1])
		elif request.method == "DELETE" and parts[-1] in roles:
			roles.remove(parts[-1])
		return httpx.Response(204)

	transport = httpx.MockTransport(handler)
	real_client = httpx.AsyncClient

	with mock.patch.multiple(
		reconcile,
		BACKEND_URL="http://backend",
		SHARED_SECRET="secret",
		DISCORD_TOKEN="token",
		DISCORD_GUILD_ID=GUILD_ID,
		PRE_MEMBER_ROLE_ID=PRE_ROLE,
		MEMBER_ROLE_IDS=MEMBER_ROLE,
		SUB_USER_ROLE_IDS=sub_user_role_ids,
		ROLE_CHANGE_LOCK=asyncio.Lock(),  # 待ちが起きたロックは、ほかのテストのイベントループでは使えない
	), mock.patch.object(
		reconcile.httpx, "AsyncClient", lambda **kwargs: real_client(transport=transport, **kwargs)
	), mock.patch.object(role_audit, "RETRY_DELAYS_SECONDS", ()):
		async def run() -> list[dict]:
			async with asyncio.timeout(5):
				results = await asyncio.gather(*(reconcile.run_reconcile("req-push") for _ in range(concurrency)))
			if audit_gate is not None:
				audit_gate.append(len(responded))
			finished.set()
			await asyncio.gather(*role_audit._send_tasks)
			return results

		result = asyncio.run(run())[0]

	return result, operations


class RunReconcileSubUserRoleTest(unittest.TestCase):
	def test_adds_sub_user_role_to_sub_users(self):
		result, operations = _run(SUB_ROLE)

		self.assertTrue(result["ok"])
		self.assertIn(("PUT", "user-sub", SUB_ROLE), operations)

	def test_does_not_add_sub_user_role_to_others(self):
		_, operations = _run(SUB_ROLE)

		sub_role_targets = {user for method, user, role in operations if role == SUB_ROLE}
		self.assertEqual(sub_role_targets, {"user-sub", "user-both", "user-sub-pre"})

	def test_skips_sub_user_role_when_not_configured(self):
		_, operations = _run("")

		self.assertFalse(any(role == SUB_ROLE for _, _, role in operations))

	def test_adds_member_role_only_to_members(self):
		# sub_user に member ロールを付けると、管理画面で外しても push のたびに戻るため付けない（#251）
		_, operations = _run(SUB_ROLE)

		member_role_targets = {user for method, user, role in operations if role == MEMBER_ROLE}
		# member と sub_user の両方の行がある人（user-both）にも付けない
		self.assertEqual(member_role_targets, {"user-member"})

	def test_does_not_add_pre_member_role_to_members_or_sub_users(self):
		_, operations = _run(SUB_ROLE)

		added_pre = {user for method, user, role in operations if method == "PUT" and role == PRE_ROLE}
		self.assertEqual(added_pre, {"user-pre"})

	def test_removes_only_pre_member_role(self):
		_, operations = _run(SUB_ROLE)

		removed = {(user, role) for method, user, role in operations if method == "DELETE"}
		self.assertEqual(removed, {(u, PRE_ROLE) for u in ("user-member", "user-sub", "user-both", "user-sub-pre")})


class RunReconcileAuditTest(unittest.TestCase):
	def test_only_needed_changes_are_sent_and_recorded(self):
		audits: list[dict] = []
		current = {
			"user-member": [MEMBER_ROLE, "other"], "user-sub": [PRE_ROLE, SUB_ROLE], "user-both": [SUB_ROLE], "user-pre": [],
			# user-sub-pre はサーバーにいない
		}
		result, operations = _run(SUB_ROLE, current, audits)

		self.assertEqual(set(operations), {("DELETE", "user-sub", PRE_ROLE), ("PUT", "user-pre", PRE_ROLE)})
		self.assertEqual((result["ok"], result["added"], result["removed"]), (True, 1, 1))
		self.assertEqual((audits[0]["operation"], audits[0]["request_id"]), ("bot_reconcile", "req-push"))
		self.assertEqual({c["discord_id"]: (c["added"], c["removed"]) for c in audits[0]["changes"]}, {
			"user-sub": ([], [PRE_ROLE]), "user-pre": ([PRE_ROLE], []),
		})

	def test_concurrent_reconciles_record_each_change_once(self):
		audits: list[dict] = []
		_run(SUB_ROLE, audits=audits, concurrency=2)

		recorded = [(c["discord_id"], r) for a in audits for c in a["changes"] for r in c["added"] + c["removed"]]
		self.assertTrue(recorded)
		self.assertEqual(len(recorded), len(set(recorded)))

	def test_rate_limited_fetch_is_retried_and_recorded(self):
		audits: list[dict] = []
		with mock.patch.object(reconcile.asyncio, "sleep", mock.AsyncMock()) as sleep, \
			self.assertLogs(reconcile.logger, level="WARNING"):
			_run(SUB_ROLE, audits=audits, rate_limits=[{"retry_after": 1.5}, {"retry_after": 0.3}])

		self.assertEqual([c.args[0] for c in sleep.await_args_list if c.args[0]], [1.5, 0.3])
		self.assertEqual(len(audits), 1)

	def test_fetch_gives_up_when_rate_limit_continues(self):
		cases = {"too many": [{"retry_after": 0.1}] * 4, "too long": [{"retry_after": 60}], "unknown": [{}]}
		for name, rate_limits in cases.items():
			with self.subTest(name), mock.patch.object(reconcile.asyncio, "sleep", mock.AsyncMock()), \
				self.assertLogs(reconcile.logger, level="WARNING"):
				audits: list[dict] = []
				result, operations = _run(SUB_ROLE, audits=audits, rate_limits=rate_limits)

				self.assertTrue(result["ok"])
				self.assertIn(("PUT", "user-pre", PRE_ROLE), operations)
				self.assertEqual(audits, [])

	def test_nothing_is_recorded_without_changes(self):
		audits: list[dict] = []
		_, operations = _run(SUB_ROLE, {"user-pre": [PRE_ROLE]}, audits)

		self.assertEqual((operations, audits), ([], []))

	def test_failed_change_is_not_recorded(self):
		audits: list[dict] = []
		result, _ = _run(SUB_ROLE, {"user-pre": [], "user-sub": []}, audits, failing=("user-pre",))

		self.assertFalse(result["ok"])
		self.assertEqual([c["discord_id"] for c in audits[0]["changes"]], ["user-sub"])

	def test_failure_to_record_does_not_change_result(self):
		with self.assertLogs("app.services.role_audit", level="WARNING"):
			result, operations = _run(SUB_ROLE, audit_status=500)

		self.assertTrue(result["ok"])
		self.assertIn(("PUT", "user-pre", PRE_ROLE), operations)

	def test_result_does_not_wait_for_recording(self):
		# push が Bot を待つのは 10 秒まで。記録が遅いだけで、同期の失敗として扱われないようにする
		audits: list[dict] = []
		responded: list[int] = []
		result, _ = _run(SUB_ROLE, audits=audits, audit_gate=responded)

		self.assertTrue(result["ok"])
		self.assertEqual(responded, [0])
		self.assertEqual(len(audits), 1)

	def test_all_targets_are_sent_without_recording_when_current_roles_are_unknown(self):
		audits: list[dict] = []
		with self.assertLogs(reconcile.logger, level="WARNING"):
			result, operations = _run(SUB_ROLE, None, audits)

		self.assertTrue(result["ok"])
		self.assertIn(("PUT", "user-pre", PRE_ROLE), operations)
		self.assertIn(("DELETE", "user-member", PRE_ROLE), operations)
		self.assertEqual(audits, [])


if __name__ == "__main__":
	unittest.main()
