"""お問い合わせの投稿先のテスト"""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import contact
from app.main import app

BODY = {"email": "user@example.com", "name": "テスト"}


@pytest.mark.parametrize(("channel_id", "status"), [("7000", 200), ("", 500)])
def test_contact_is_sent_only_to_the_configured_channel(monkeypatch, channel_id, status):
	send = AsyncMock(return_value={"id": "1"})
	monkeypatch.setattr(contact, "send_message_to_channel", send)
	monkeypatch.setattr(contact, "DISCORD_BOT_TOKEN", "token")
	monkeypatch.setattr(contact, "DISCORD_SYSTEM_ADMIN_CHANNEL_ID", channel_id)
	monkeypatch.setattr(contact, "enforce_rate_limit", AsyncMock())

	response = TestClient(app).post("/api/v1/contact/submit", json=BODY)

	assert response.status_code == status
	assert [call.kwargs["channel_id"] for call in send.await_args_list] == ([channel_id] if channel_id else [])
