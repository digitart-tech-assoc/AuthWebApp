"""役割: メールの送信先の切り替え（MAIL_BACKEND）と、開発環境用の SMTP 送信

本番は Brevo の API で送る。開発環境では smtp にして、ローカルの受信ツール（Mailpit）に送る（#423）。
"""

from __future__ import annotations

import os
import smtplib
from email.headerregistry import Address
from email.message import EmailMessage
from typing import Any

from app.core.constants import DEV_ENVS

BREVO = "brevo"
SMTP = "smtp"

SMTP_TIMEOUT_SECONDS = 10.0


def mail_backend() -> str:
	"""MAIL_BACKEND の値。未設定なら brevo"""
	return os.getenv("MAIL_BACKEND", "").strip().lower() or BREVO


def validate_mail_backend(env: str) -> None:
	"""MAIL_BACKEND が不正な値のとき、または開発環境以外で smtp のときは起動を止める。

	smtp は認証も暗号化もせずに送るため、本番で使うと認証コードが届かず、漏えいのおそれもある。
	"""
	backend = mail_backend()
	if backend not in (BREVO, SMTP):
		raise RuntimeError("MAIL_BACKEND must be 'brevo' or 'smtp'")
	if backend == SMTP and env not in DEV_ENVS:
		raise RuntimeError("MAIL_BACKEND=smtp is allowed only in development")


def send_via_smtp(payload: dict[str, Any]) -> None:
	"""Brevo の API に渡すのと同じ形の内容を、SMTP で送る（同期処理）"""
	sender, recipient = payload["sender"], payload["to"][0]
	message = EmailMessage()
	message["Subject"] = payload["subject"]
	message["From"] = Address(sender["name"] or "", addr_spec=sender["email"] or "noreply@example.com")
	message["To"] = Address(recipient["name"], addr_spec=recipient["email"])
	message.set_content(payload["textContent"])
	message.add_alternative(payload["htmlContent"], subtype="html")

	host = os.getenv("SMTP_HOST") or "localhost"
	port = int(os.getenv("SMTP_PORT") or 1025)
	with smtplib.SMTP(host, port, timeout=SMTP_TIMEOUT_SECONDS) as smtp:
		smtp.send_message(message)
