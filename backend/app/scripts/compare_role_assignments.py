"""役割: push で Discord に送るロールの割当を、今のテーブルと新しいテーブルで比べる（#369）

読み取りを切り替える前に、だれのロールも変わらないことを確かめるために使う。何も書き込まない。
今は role_member_assignments、切り替えた後は role_assignments と、会員種別・admin から計算したロールを使う。

使い方（Backend のコンテナ内で実行する。DATABASE_URL と、会員種別のロール ID の環境変数が必要）:
	python -m app.scripts.compare_role_assignments

出力するのは件数とロール ID・Discord ID だけ。differences が空なら終了コード 0、差があれば 1 で終わる。
期限が切れてまだ外していない仮会員は、意図した差として expected_expired_pre_members に分け、終了コードに含めない。
"""

from __future__ import annotations

import json
import sys
from typing import Any

from app.core.membership_roles import missing_membership_role_id_env_vars
from app.db.connection import _connect
from app.db.role_assignment_repository import compare_assignments


def run() -> dict[str, Any]:
	missing = missing_membership_role_id_env_vars()
	if missing:
		# 未設定の種別のロールは計算できず、正しく比べられない
		return {"error": "会員種別のロール ID が設定されていません", "missing_env_vars": missing}
	with _connect() as conn:
		with conn.cursor() as cur:
			differences, expired = compare_assignments(cur)
	return {
		"difference_count": sum(len(added) + len(removed) for added, removed in differences.values()),
		"differences": {role_id: {"added": added, "removed": removed} for role_id, (added, removed) in differences.items()},
		"expected_expired_pre_members": expired,
	}


def main() -> int:
	result = run()
	print(json.dumps(result, ensure_ascii=False, indent=2))
	return 1 if "error" in result or result["difference_count"] else 0


if __name__ == "__main__":
	sys.exit(main())
