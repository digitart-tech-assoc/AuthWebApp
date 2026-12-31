"""役割: 今の権限（user_memberships）と、新しい権限（memberships。ビュー account_app_roles）を比べる（#368）

権限の判定を切り替える（#369）前に、全員の権限が変わらないことを確かめるために使う。何も書き込まない。

使い方（Backend のコンテナ内で実行する。DATABASE_URL が必要）:
	python -m app.scripts.compare_app_roles

出力するのは件数と Discord ID だけ。differences が空なら終了コード 0、差があれば 1 で終わる。
仮会員の期限は新旧で規則が違うため、期限切れによる差は「意図した差」として expected_expired_pre_members に分け、終了コードに含めない。
"""

from __future__ import annotations

import json
import sys
from typing import Any

from app.db.connection import _connect
from app.db.membership_history import compare_app_roles


def run() -> dict[str, Any]:
	with _connect() as conn:
		with conn.cursor() as cur:
			rows = compare_app_roles(cur)
	differences: dict[str, list[str]] = {}
	expired: list[str] = []
	for discord_id, old, new, is_expired in rows:
		if old == new:
			continue
		if is_expired and (old, new) == ("pre_member", "none"):
			expired.append(discord_id)
		else:
			differences.setdefault(f"{old} -> {new}", []).append(discord_id)
	return {
		"accounts": len(rows),
		"difference_count": sum(len(ids) for ids in differences.values()),
		"differences": differences,
		"expected_expired_pre_members": expired,
	}


def main() -> int:
	result = run()
	print(json.dumps(result, indent=2))
	return 1 if result["difference_count"] else 0


if __name__ == "__main__":
	sys.exit(main())
