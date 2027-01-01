"""push（POST /api/v1/roles/push）の同時実行を防ぐテスト（#180）"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from app.api.v1 import roles as roles_api
from app.db.audit_repository import AuditContext

AUDIT = AuditContext(request_id="req-push", actor_sub="sub-1", actor_discord_id="111")


@pytest.mark.asyncio
async def test_second_push_is_rejected_while_running():
	started = asyncio.Event()
	release = asyncio.Event()

	async def _slow_push(_audit):
		started.set()
		await release.wait()
		return {"ok": True}

	with patch.object(roles_api, "_push_roles", side_effect=_slow_push) as push:
		first = asyncio.create_task(roles_api.push_roles_to_discord({}, AUDIT))
		await started.wait()
		with pytest.raises(HTTPException) as exc_info:
			await roles_api.push_roles_to_discord({}, AUDIT)
		assert exc_info.value.status_code == 409
		assert exc_info.value.detail["code"] == "push_in_progress"
		assert push.call_count == 1

		# 拒否した呼び出しが、実行中の印を消していない
		with pytest.raises(HTTPException):
			await roles_api.push_roles_to_discord({}, AUDIT)

		release.set()
		assert await first == {"ok": True}
		# 終われば、また実行できる
		assert await roles_api.push_roles_to_discord({}, AUDIT) == {"ok": True}


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [HTTPException(status_code=502), RuntimeError("failed"), asyncio.CancelledError()])
async def test_push_can_run_again_after_failure(error):
	with patch.object(roles_api, "_push_roles", new_callable=AsyncMock, side_effect=[error, {"ok": True}]):
		with pytest.raises(type(error)):
			await roles_api.push_roles_to_discord({}, AUDIT)
		assert await roles_api.push_roles_to_discord({}, AUDIT) == {"ok": True}
