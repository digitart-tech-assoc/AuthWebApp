"""メールの送信先の切り替え（MAIL_BACKEND, #423）のテスト"""

from __future__ import annotations

import smtplib
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.services import mail_backend
from app.services.brevo_client import BrevoClient

RECIPIENT = "sample@example.com"


@pytest.fixture
def brevo_post(monkeypatch):
	"""Brevo への通信を差し替える"""
	request = httpx.Request("POST", "https://api.brevo.com/v3/smtp/email")
	post = AsyncMock(return_value=httpx.Response(201, json={"messageId": "m1"}, request=request))
	monkeypatch.setattr(httpx.AsyncClient, "post", post)
	return post


@pytest.fixture
def smtp(monkeypatch):
	"""SMTP の接続を差し替え、接続先と送った内容を記録する"""
	factory = MagicMock()
	monkeypatch.setattr(smtplib, "SMTP", factory)
	return factory


def use_smtp(monkeypatch):
	monkeypatch.setenv("MAIL_BACKEND", "smtp")
	monkeypatch.setenv("SMTP_HOST", "mailpit")
	monkeypatch.setenv("SMTP_PORT", "1025")
	monkeypatch.delenv("BREVO_API_KEY", raising=False)


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [None, "", "brevo"])
async def test_sends_via_brevo_by_default(monkeypatch, brevo_post, smtp, value):
	if value is None:
		monkeypatch.delenv("MAIL_BACKEND", raising=False)
	else:
		monkeypatch.setenv("MAIL_BACKEND", value)
	monkeypatch.setenv("BREVO_API_KEY", "dummy")

	result = await BrevoClient().send_otp_email(RECIPIENT, "123456", "contact")

	assert result == {"message_id": "m1", "status": "success"}
	brevo_post.assert_awaited_once()
	smtp.assert_not_called()


def test_brevo_requires_the_api_key(monkeypatch):
	monkeypatch.delenv("MAIL_BACKEND", raising=False)
	monkeypatch.delenv("BREVO_API_KEY", raising=False)
	with pytest.raises(ValueError):
		BrevoClient()


@pytest.mark.asyncio
async def test_smtp_sends_both_mails_without_brevo(monkeypatch, brevo_post, smtp):
	use_smtp(monkeypatch)
	client = BrevoClient()

	otp = await client.send_otp_email(RECIPIENT, "123456", "contact")
	invite = await client.send_invite_email(RECIPIENT, "https://discord.example/abc", "contact")

	assert (otp["status"], invite["status"]) == ("success", "success")
	brevo_post.assert_not_awaited()
	assert smtp.call_args.args == ("mailpit", 1025)
	sent = [call.args[0] for call in smtp.return_value.__enter__.return_value.send_message.call_args_list]
	assert [m["To"].addresses[0].addr_spec for m in sent] == [RECIPIENT, RECIPIENT]
	for message, text in zip(sent, ("123456", "https://discord.example/abc")):
		assert text in message.get_body(("plain",)).get_content()
		assert text in message.get_body(("html",)).get_content()


@pytest.mark.asyncio
async def test_smtp_failure_is_returned_without_logging_the_recipient(monkeypatch, smtp, caplog):
	use_smtp(monkeypatch)
	smtp.return_value.__enter__.return_value.send_message.side_effect = smtplib.SMTPRecipientsRefused(
		{RECIPIENT: (550, b"refused")},
	)
	with caplog.at_level("DEBUG"):
		result = await BrevoClient().send_otp_email(RECIPIENT, "123456", "contact")

	assert result["status"] == "failed"
	assert "SMTPRecipientsRefused" in caplog.text
	for secret in (RECIPIENT, "123456"):
		assert secret not in caplog.text
		assert secret not in result["error"]


@pytest.mark.parametrize("env", ["production", "", "staging"])
def test_smtp_is_rejected_outside_development(monkeypatch, env):
	monkeypatch.setenv("MAIL_BACKEND", "smtp")
	with pytest.raises(RuntimeError):
		mail_backend.validate_mail_backend(env)


@pytest.mark.parametrize("env", ["development", "dev", "local"])
def test_smtp_is_allowed_in_development(monkeypatch, env):
	monkeypatch.setenv("MAIL_BACKEND", "smtp")
	mail_backend.validate_mail_backend(env)


def test_unknown_backend_is_rejected(monkeypatch):
	monkeypatch.setenv("MAIL_BACKEND", "mailpit")
	with pytest.raises(RuntimeError):
		mail_backend.validate_mail_backend("development")


def test_brevo_is_allowed_in_production(monkeypatch):
	monkeypatch.delenv("MAIL_BACKEND", raising=False)
	mail_backend.validate_mail_backend("production")


def test_backend_does_not_start_in_production_with_smtp(monkeypatch):
	monkeypatch.setenv("MAIL_BACKEND", "smtp")
	monkeypatch.setattr(main, "_fastapi_env", "production")
	monkeypatch.setattr(main, "validate_shared_secret", lambda env: None)
	monkeypatch.setattr(main, "validate_membership_role_ids", lambda env: None)
	with pytest.raises(RuntimeError, match="MAIL_BACKEND"):
		with TestClient(main.app):
			pass
