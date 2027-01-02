"""役割: 開発環境専用 — 見かけの権限（#471）

開発用のロール切り替え（/api/v1/dev）が選んだ権限を、このプロセスのメモリだけに置く。DB には書かないため、
どの順に切り替えても会員種別・支払い・履歴は変わらない。Backend を再起動すると、全員が本来の権限に戻る。
"""

from __future__ import annotations

import os
from typing import NamedTuple

from app.core.constants import DEV_ENVS


class RoleOverride(NamedTuple):
	"""見かけの権限と支払い状態"""
	role: str
	is_paid: bool


_overrides: dict[str, RoleOverride] = {}


def is_dev_env() -> bool:
	"""FASTAPI_ENV が開発環境の値か（未設定や未知の値は本番として扱う）"""
	return os.getenv("FASTAPI_ENV", "").strip().lower() in DEV_ENVS


def get_role_override(sub: str) -> RoleOverride | None:
	"""見かけの権限を返す。開発環境でなければ、残っていても使わない（多層防御）。"""
	return _overrides.get(sub) if is_dev_env() else None


def set_role_override(sub: str, override: RoleOverride | None) -> None:
	"""見かけの権限を設定する。None なら本来の権限に戻す。"""
	if override is None:
		_overrides.pop(sub, None)
	elif is_dev_env():
		_overrides[sub] = override
