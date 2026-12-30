"""役割: 最後の push の後に Discord で直接変更されたロールの検出（#323）"""

from __future__ import annotations

from typing import Any

from app.db.push_baseline_repository import BASELINE_FIELDS
from app.services.discord_client import build_role_edit_payload


def detect_role_drift(
	db_roles: list[dict[str, Any]],
	discord_roles: list[dict[str, Any]],
	baselines: dict[str, dict[str, Any]],
	guild_id: str,
	membership_ids: set[str],
	bot_position: int | None,
) -> dict[str, list[dict[str, Any]]]:
	"""push すると失われる、Discord で直接行われた変更を返す。

	- changed: 基準値から変わり、DB の値とも違うロール（変わったフィールドごとの Discord の値）
	- added: DB になく、push で削除されるロール
	- removed: Discord で削除されたロール（会員種別のロール以外は push で作り直される）
	基準値がないロールは DB の値と比べる。通常は保存と push を続けて行うため、保存の前なら DB の値が最後に反映した値になる。
	push で変更しないロール（@everyone・managed・Bot の最上位ロール以上）は changed / added に含めない。
	Bot より上かどうかは、Discord の今の位置と bot_position で判定する。DB の is_locked は push のときにしか更新されず、
	Bot を上に移した直後は古いため使わない。bot_position が None（特定できない）なら、見落とさないよう除かずに返す。
	"""
	db_by_id = {r["role_id"]: r for r in db_roles}
	discord_by_id = {r["role_id"]: r for r in discord_roles}
	changed, added = [], []
	for role_id, actual in discord_by_id.items():
		if role_id == guild_id or actual.get("managed"):
			continue
		if bot_position is not None and actual["position"] >= bot_position:
			continue
		saved = db_by_id.get(role_id)
		if saved is None:
			# 基準値があれば、画面で削除したロールの削除が前の push で失敗したもの（Discord での変更ではない）
			if role_id not in baselines:
				added.append({"role_id": role_id, "name": actual["name"]})
			continue
		overwritten = build_role_edit_payload(saved, actual)
		drifted = build_role_edit_payload(baselines.get(role_id, saved), actual)
		fields = [f for f in BASELINE_FIELDS if f in drifted and f in overwritten]
		if fields:
			changed.append({"role_id": role_id, "name": saved["name"], "discord": {f: actual[f] for f in fields}})
	removed = [
		{"role_id": r["role_id"], "name": r["name"], "recreated": r["role_id"] not in membership_ids}
		for r in db_roles
		if r["role_id"] not in discord_by_id and r["role_id"] != guild_id and not r["role_id"].startswith("draft-")
	]
	return {"changed": changed, "added": added, "removed": removed}
