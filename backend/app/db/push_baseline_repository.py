"""役割: 最後に push で Discord に反映できたロールの値（基準値）の保存と取得（#323）"""

from __future__ import annotations

from typing import Any

from app.db.connection import _connect

# push で Discord に反映するフィールド（discord_client.build_role_edit_payload の対象と同じ）
BASELINE_FIELDS = ("name", "color", "hoist", "mentionable", "permissions")


def fetch_push_baselines() -> dict[str, dict[str, Any]]:
	"""ロール ID -> 基準値"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute("SELECT role_id, name, color, hoist, mentionable, permissions FROM role_push_baselines")
			return {row[0]: dict(zip(BASELINE_FIELDS, row[1:])) for row in cur.fetchall()}


def save_push_baselines(roles: list[dict[str, Any]], keep_ids: set[str]) -> None:
	"""roles の値を基準値として保存する。keep_ids（Discord にあるロールの ID）にないロールの基準値は消し、
	keep_ids にあって roles にないロールの基準値は変えない。"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute("DELETE FROM role_push_baselines WHERE role_id <> ALL(%s)", (sorted(keep_ids),))
			for role in sorted(roles, key=lambda r: r["role_id"]):
				cur.execute(
					"""
					INSERT INTO role_push_baselines (role_id, name, color, hoist, mentionable, permissions)
					VALUES (%s, %s, %s, %s, %s, %s)
					ON CONFLICT (role_id) DO UPDATE SET
						name = EXCLUDED.name,
						color = EXCLUDED.color,
						hoist = EXCLUDED.hoist,
						mentionable = EXCLUDED.mentionable,
						permissions = EXCLUDED.permissions,
						pushed_at = now()
					""",
					(role["role_id"], *(role[f] for f in BASELINE_FIELDS)),
				)
		conn.commit()
