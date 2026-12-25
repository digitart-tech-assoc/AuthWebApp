"""役割: Bot が Discord のロールを付け外しした記録を Backend に送る（#229）

監査ログ（role_audit_logs）への書き込みは Backend が行う。送るのは Discord ID とロール ID だけ。
"""

from __future__ import annotations

import logging
import os

import httpx

logger = logging.getLogger(__name__)

BACKEND_URL = os.getenv("BACKEND_URL", "http://backend:8000")
SHARED_SECRET = os.getenv("SHARED_SECRET", "")

OP_MEMBER_JOIN = "bot_member_join"
OP_RECONCILE = "bot_reconcile"


async def record_role_changes(operation: str, changes: list[dict], request_id: str | None = None) -> None:
	"""実際に付け外ししたロールを記録する。失敗してもログに残すだけで、例外は出さない。

	changes は {"discord_id": str, "added": [ロール ID], "removed": [ロール ID]} の一覧。
	"""
	if not changes:
		return
	try:
		async with httpx.AsyncClient(timeout=10.0) as client:
			response = await client.post(
				f"{BACKEND_URL}/api/v1/members/internal/role-audit-logs",
				json={"operation": operation, "request_id": request_id, "changes": changes},
				headers={"Authorization": f"Bearer {SHARED_SECRET}"},
			)
		if response.status_code != 200:
			logger.error("Failed to record role changes: operation=%s status=%d", operation, response.status_code)
	except Exception as e:
		logger.error("Failed to record role changes: operation=%s (%s)", operation, type(e).__name__)
