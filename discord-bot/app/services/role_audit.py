"""役割: Bot が Discord のロールを付け外しした記録を Backend に送る（#229）

監査ログ（role_audit_logs）への書き込みは Backend が行う。送るのは Discord ID とロール ID だけ。
通信エラーと 5xx のときは間隔を空けて送り直す。Backend は同じ request_id の記録を 1 回だけ保存するため、
保存後に応答だけが失われた場合に送り直しても、二重にはならない。
"""

from __future__ import annotations

import asyncio
import logging
import os
import uuid

import httpx

logger = logging.getLogger(__name__)

BACKEND_URL = os.getenv("BACKEND_URL", "http://backend:8000")
SHARED_SECRET = os.getenv("SHARED_SECRET", "")

OP_MEMBER_JOIN = "bot_member_join"
OP_RECONCILE = "bot_reconcile"

# 失敗したときに、次に送るまで待つ秒数。Backend の再デプロイが終わるのを待つ
RETRY_DELAYS_SECONDS = (5.0, 30.0, 120.0)

# 「現在のロールの確認 → 付け外し」を 1 つずつ行うためのロック（サーバー参加時の付与と reconcile で共有する）。
# 重なると、1 回の変更を両方が自分の変更として記録するため
ROLE_CHANGE_LOCK = asyncio.Lock()

# 実行中の送信。参照を持たないと、終わる前に破棄されることがある
_send_tasks: set[asyncio.Task] = set()


def record_role_changes(operation: str, changes: list[dict], request_id: str | None = None) -> None:
	"""実際に付け外ししたロールを記録する。失敗してもログに残すだけで、例外は出さない。

	送信はすべて裏で行い、呼び出し元（push の応答など）を待たせない。
	request_id を省略すると新しい値を作る。
	changes は {"discord_id": str, "added": [ロール ID], "removed": [ロール ID]} の一覧。
	"""
	if not changes:
		return
	body = {"operation": operation, "request_id": request_id or str(uuid.uuid4()), "changes": changes}
	task = asyncio.create_task(_send_with_retries(body))
	_send_tasks.add(task)
	task.add_done_callback(_send_tasks.discard)


async def _send_with_retries(body: dict) -> None:
	if await _send(body, will_retry=bool(RETRY_DELAYS_SECONDS)):
		return
	for i, delay in enumerate(RETRY_DELAYS_SECONDS, start=1):
		await asyncio.sleep(delay)
		if await _send(body, will_retry=i < len(RETRY_DELAYS_SECONDS)):
			return


async def _send(body: dict, will_retry: bool) -> bool:
	"""1 回送る。送り直しが要らなければ（成功、または送り直しても直らない失敗なら）True を返す。"""
	try:
		async with httpx.AsyncClient(timeout=10.0) as client:
			response = await client.post(
				f"{BACKEND_URL}/api/v1/members/internal/role-audit-logs",
				json=body,
				headers={"Authorization": f"Bearer {SHARED_SECRET}"},
			)
		if response.status_code == 200:
			return True
		failure, retryable = f"status={response.status_code}", response.status_code >= 500
	except Exception as e:
		failure, retryable = type(e).__name__, isinstance(e, httpx.TransportError)
	if retryable and will_retry:
		logger.warning("Failed to record role changes, retrying: operation=%s (%s)", body["operation"], failure)
	else:
		logger.error("Failed to record role changes: operation=%s (%s)", body["operation"], failure)
	return not retryable
