"""役割: 今の会員のロールの割当を、学生プロフィールの内容（学部学科・学年）に合わせる（#351・#352）

既定では差分を表示するだけで、何も書き込まない。対応表（app/core/profile_roles.py）にあるロールだけを変える。

使い方（Backend のコンテナ内で実行する。DATABASE_URL・DISCORD_TOKEN・DISCORD_GUILD_ID の環境変数が必要）:
	python -m app.scripts.sync_profile_roles             # 件数の確認だけ（dry-run）
	python -m app.scripts.sync_profile_roles --details   # 人ごとの差分（Discord ID とロール ID）も表示する
	python -m app.scripts.sync_profile_roles --apply     # 反映する（監査ログに記録する）

Bot が操作できないロールは、push で反映されないため変えない（#418）。判定のために Discord に問い合わせ、
Bot が操作できるロールを特定できなければ、何も変えずに終了する。

変えるのは DB の割当だけ。反映したあと、管理画面から push すると Discord のロールにも反映される。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from collections import Counter

from app.api.v1.roles import fetch_bot_role_control
from app.db.audit_repository import OP_PROFILE_ROLE_BACKFILL, AuditContext
from app.db.connection import _connect
from app.db.profile_role_repository import (
	apply_role_plans,
	fetch_department_roles,
	fetch_grade_roles,
	fetch_profile_role_plans,
)

ACTOR_SUB = "maintenance-script"


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(description="ロールの割当を、学生プロフィールの内容に合わせる（#351・#352）")
	parser.add_argument("--apply", action="store_true", help="変更を反映する（指定しなければ差分の確認だけ）")
	parser.add_argument("--details", action="store_true", help="人ごとの差分を表示する")
	args = parser.parse_args(argv)

	bot_control = asyncio.run(fetch_bot_role_control())
	if bot_control is None:
		print("the roles the bot can manage could not be determined; nothing was changed", file=sys.stderr)
		return 1

	request_id = str(uuid.uuid4())
	audit = AuditContext(request_id, ACTOR_SUB, None, OP_PROFILE_ROLE_BACKFILL) if args.apply else None
	added_counts: Counter[str] = Counter()
	removed_counts: Counter[str] = Counter()
	details = []
	with _connect() as conn:
		with conn.cursor() as cur:
			department_roles = fetch_department_roles(cur, bot_control.unmanageable)
			grade_roles = fetch_grade_roles(cur, bot_control.unmanageable)
			unmanageable = {**department_roles.unmanageable, **grade_roles.unmanageable}
			if not department_roles.role_ids and not grade_roles.role_ids and not unmanageable:
				print("no roles in the categories match the department or grade role names", file=sys.stderr)
				return 1
			targets = fetch_profile_role_plans(cur, department_roles, grade_roles)
			for discord_id, plans in targets:
				added, removed = apply_role_plans(cur, discord_id, plans, audit)
				added_counts.update(added)
				removed_counts.update(removed)
				if added or removed:
					details.append({"discord_id": discord_id, "added": added, "removed": removed})
		# dry-run でも同じ処理を行い、確定せずに戻すことで、反映したときと同じ差分を示す
		if args.apply:
			conn.commit()
		else:
			conn.rollback()

	department_managed = frozenset(department_roles.role_ids.values())
	print(json.dumps({
		"mode": "apply" if args.apply else "dry-run",
		"request_id": request_id if args.apply else None,
		# 1 つに決まらなかったロール名（学部学科・学年）
		"unresolved_role_names": [*department_roles.unresolved, *grade_roles.unresolved],
		# Bot が操作できないため、付け外しの対象から除いたロール（ロール名 -> ロール ID）
		"unmanageable_roles": unmanageable,
		"profiles": len(targets),
		# 付けるロールが決まらないか Bot が操作できず、学部学科のロールを変えなかった人数
		"skipped_members": sum(
			all(plan.managed != department_managed for plan in plans) for _, plans in targets
		),
		"changed_members": len(details),
		"added_by_role": dict(sorted(added_counts.items())),
		"removed_by_role": dict(sorted(removed_counts.items())),
		**({"details": details} if args.details else {}),
	}, ensure_ascii=False, indent=2))
	return 0


if __name__ == "__main__":
	sys.exit(main())
