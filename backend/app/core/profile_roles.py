"""役割: 学生プロフィールの内容と Discord ロールの対応（#351）

対応は環境変数の JSON で指定する。対応に含まれるロールだけを操作し、ほかのロールには触れない。
環境変数はテストや設定変更に追従できるよう、呼び出しのたびに読む。
"""

from __future__ import annotations

import json
import logging
import os
from typing import NamedTuple

logger = logging.getLogger(__name__)

# {"文学部 英米文学科": "<ロール ID>", ...}。キーは画面の学部学科の一覧（frontend/src/lib/validation.ts）と同じ文字列
DEPARTMENT_ROLE_IDS_ENV = "DEPARTMENT_ROLE_IDS"


class RolePlan(NamedTuple):
	"""1 種類の項目（学部学科など）で操作するロール。managed のうち、desired だけを付け、残りを外す。"""

	managed: frozenset[str]
	desired: frozenset[str]


def _load_role_map(env_var: str) -> dict[str, tuple[str, ...]]:
	"""環境変数の JSON（値はロール ID、またはその配列）を読む。未設定や形式の誤りでは空の辞書を返す。"""
	raw = os.getenv(env_var, "").strip()
	if not raw:
		return {}
	try:
		parsed = json.loads(raw)
		role_map = {
			key: tuple(value) if isinstance(value, list) else (value,)
			for key, value in parsed.items()
		}
	except (ValueError, AttributeError):
		role_map = None
	if role_map is None or not all(
		isinstance(role_id, str) and role_id.isascii() and role_id.isdigit()
		for role_ids in role_map.values() for role_id in role_ids
	):
		# 一部だけ使うと、読めなかったロールを外し損ねるため、全体を使わない
		logger.error("%s is not a valid JSON object of role IDs; these roles are not changed", env_var)
		return {}
	return role_map


def _role_plan(env_var: str, key: str) -> RolePlan | None:
	role_map = _load_role_map(env_var)
	if not role_map:
		return None
	managed = frozenset(role_id for role_ids in role_map.values() for role_id in role_ids)
	return RolePlan(managed, frozenset(role_map.get(key, ())))


def department_role_plan(department: str) -> RolePlan | None:
	"""学部学科のロールの付け外しを返す。対応にない学部学科では、どのロールも付けない。未設定なら None。"""
	return _role_plan(DEPARTMENT_ROLE_IDS_ENV, department.strip())
