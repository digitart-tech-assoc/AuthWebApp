"""役割: ロールの全体の並び順を導く（#327）

position はカテゴリ内の順序（大きいほど上）として扱い、全体の順序は保存しない。
マニフェストの取得・push・member によるロール作成のすべてで、この関数を使う。
画面にも同じ規則の関数がある（frontend/src/app/roles/_components/roleOrder.ts）。変えるときは両方を変える。
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any


def sort_roles(categories: Iterable[dict[str, Any]], roles: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
	"""ロールを上から並べて返す。

	1. Bot の最上位ロール以上のロール（is_locked）: position の降順
	2. カテゴリに属するロール: カテゴリの display_order の昇順、カテゴリ内は position の降順
	3. 未分類のロール（ないカテゴリを指すロールを含む）: position の降順
	同じ値のときは、カテゴリは名前と ID、ロールは名前と ID の順に並べる。
	"""
	ordered_categories = sorted(categories, key=lambda c: (c["display_order"], c["name"], c["id"]))
	category_rank = {c["id"]: rank for rank, c in enumerate(ordered_categories)}

	def _key(role: dict[str, Any]) -> tuple:
		group = -1 if role.get("is_locked") else category_rank.get(role.get("category_id"), len(category_rank))
		return (group, -int(role.get("position", 0)), str(role.get("name", "")), role["role_id"])

	return sorted(roles, key=_key)


def position_at_bottom(roles: Iterable[dict[str, Any]], category_id: str | None) -> int:
	"""カテゴリ（None は未分類）の末尾に入れるロールの position を返す。ほかのロールの position は変えなくてよい。"""
	positions = [int(r["position"]) for r in roles if r["category_id"] == category_id and not r["is_locked"]]
	return min(positions) - 1 if positions else 1
