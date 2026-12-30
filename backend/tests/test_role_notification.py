"""新規ロールの作成を Discord に知らせる処理のテスト"""
from __future__ import annotations

import json
import logging
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.api.v1 import roles as roles_api
from app.db.audit_repository import AuditContext
from app.services import discord_client, role_notification
from tests.test_self_create_role import _Discord, _self_create, db  # noqa: F401

CHANNEL_ID = "7000"
AUDIT = AuditContext(request_id="req-push", actor_sub="sub-1", actor_discord_id="111")


@pytest.fixture
def send(monkeypatch):
	mock = AsyncMock(return_value={"id": "1"})
	monkeypatch.setattr(role_notification, "DISCORD_SYSTEM_MEMBER_CHANNEL_ID", CHANNEL_ID)
	monkeypatch.setattr(role_notification, "send_message_to_channel", mock)
	return mock


# --- 送信内容 ---

@pytest.mark.asyncio
async def test_posts_plain_silent_message_mentioning_only_created_roles():
	requests = []

	def handler(request: httpx.Request) -> httpx.Response:
		requests.append(request)
		return httpx.Response(200, json={"id": "1"})

	async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
		await discord_client.send_message_to_channel(
			CHANNEL_ID, "token", content="<@&11>", client=client, silent=True, mention_role_ids=["11"],
		)
		await discord_client.send_message_to_channel(CHANNEL_ID, "token", embed={"title": "t"}, client=client)

	assert requests[0].url.path.endswith(f"/channels/{CHANNEL_ID}/messages")
	assert json.loads(requests[0].content) == {
		"content": "<@&11>", "flags": 4096, "allowed_mentions": {"parse": [], "roles": ["11"]},
	}
	# 既存の呼び出し（お問い合わせ）の送信内容は変わらない
	assert json.loads(requests[1].content) == {"embeds": [{"title": "t"}]}


@pytest.mark.asyncio
async def test_multiple_roles_are_joined_into_one_message(send):
	await role_notification.notify_roles_created(["11", "12"], "token")

	send.assert_awaited_once()
	assert send.await_args.args == (CHANNEL_ID, "token")
	assert "新しいロール <@&11> <@&12> が作成されました。" in send.await_args.kwargs["content"]
	assert send.await_args.kwargs["silent"] is True
	assert send.await_args.kwargs["mention_role_ids"] == ["11", "12"]
	assert "embed" not in send.await_args.kwargs


@pytest.mark.asyncio
async def test_many_roles_are_split_within_discord_content_limit(send):
	role_ids = [str(10**19 + i) for i in range(role_notification.MAX_ROLES_PER_MESSAGE + 1)]

	await role_notification.notify_roles_created(role_ids, "token")

	assert send.await_count == 2
	assert all(len(call.kwargs["content"]) <= 2000 for call in send.await_args_list)
	assert [r for call in send.await_args_list for r in call.kwargs["mention_role_ids"]] == role_ids


@pytest.mark.asyncio
async def test_nothing_is_sent_without_channel_or_roles(send, monkeypatch):
	await role_notification.notify_roles_created([], "token")
	monkeypatch.setattr(role_notification, "DISCORD_SYSTEM_MEMBER_CHANNEL_ID", "")
	await role_notification.notify_roles_created(["11"], "token")

	send.assert_not_called()


# --- self-create ---

@pytest.mark.asyncio
async def test_self_create_notifies_after_assignment(db, send):  # noqa: F811
	discord = _Discord()
	send.side_effect = lambda *args, **kwargs: discord.add.assert_awaited_once()

	result = await _self_create(db, discord)

	assert result["assigned"] is True
	send.assert_awaited_once()
	assert send.await_args.kwargs["mention_role_ids"] == ["900"]


@pytest.mark.asyncio
async def test_self_create_succeeds_when_notification_fails(db, send, caplog):  # noqa: F811
	send.side_effect = RuntimeError("secret detail")

	with caplog.at_level(logging.WARNING, logger=role_notification.logger.name):
		result = await _self_create(db)

	assert result["ok"] is True
	assert result["assigned"] is True
	assert "Failed to notify created roles" in caplog.text
	assert "secret detail" not in caplog.text


@pytest.mark.asyncio
async def test_self_create_does_not_notify_when_creation_fails(db, send):  # noqa: F811
	with pytest.raises(roles_api.HTTPException):
		await _self_create(db, _Discord(create_error=Exception("boom")))

	send.assert_not_called()


# --- push ---

async def _push(manifest: dict, created_real_ids: set[str], apply_diffs: AsyncMock) -> dict:
	sync_result = (0, len(created_real_ids), 0, 0, created_real_ids, set(), [], {}, {})
	with patch.object(roles_api, "_get_token", return_value="token"), \
		patch.object(roles_api, "fetch_manifest", return_value=manifest), \
		patch.object(roles_api, "fetch_guild_roles", new=AsyncMock(return_value=[])), \
		patch.object(roles_api, "_refresh_locked_roles", new=AsyncMock()), \
		patch.object(roles_api, "_save_push_baselines", new_callable=AsyncMock), \
		patch.object(roles_api, "_sync_role_definitions", new=AsyncMock(return_value=sync_result)), \
		patch.object(roles_api, "_reorder_roles", new=AsyncMock(return_value=(0, []))), \
		patch.object(roles_api, "_apply_role_assignment_diffs", new=apply_diffs), \
		patch.object(roles_api, "_notify_bot_to_reconcile", new=AsyncMock(return_value=True)):
		return await roles_api.push_roles_to_discord({}, AUDIT)


@pytest.mark.asyncio
async def test_push_notifies_only_created_self_assignable_roles(send):
	manifest = {
		"categories": [
			{"id": "cat-game", "name": "ゲーム", "is_restricted": False},
			{"id": "cat-admin", "name": "運営", "is_restricted": True},
			{"id": "cat-grade", "name": "学年", "is_restricted": False},
		],
		"roles": [
			{"role_id": "1", "category_id": "cat-game", "permissions": 0},
			{"role_id": "2", "category_id": "cat-game", "permissions": 0},
			{"role_id": "3", "category_id": "cat-admin", "permissions": 0},
			{"role_id": "4", "category_id": "cat-grade", "permissions": 0},
			{"role_id": "5", "category_id": None, "permissions": 0},
			{"role_id": "6", "category_id": "cat-game", "permissions": 8},
			{"role_id": "existing", "category_id": "cat-game", "permissions": 0},
		],
	}
	apply_diffs = AsyncMock(return_value=(0, 0, 0, []))
	send.side_effect = lambda *args, **kwargs: apply_diffs.assert_awaited_once()

	result = await _push(manifest, {"1", "2", "3", "4", "5", "6"}, apply_diffs)

	assert result["ok"] is True
	send.assert_awaited_once()
	assert send.await_args.kwargs["mention_role_ids"] == ["1", "2"]


@pytest.mark.asyncio
async def test_push_without_created_roles_does_not_notify(send):
	manifest = {
		"categories": [{"id": "cat-game", "name": "ゲーム", "is_restricted": False}],
		"roles": [{"role_id": "1", "category_id": "cat-game", "permissions": 0}],
	}

	await _push(manifest, set(), AsyncMock(return_value=(0, 0, 0, [])))

	send.assert_not_called()
