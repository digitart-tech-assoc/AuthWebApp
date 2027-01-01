"""役割: 人（people）と Discord アカウント（discord_accounts）を今のテーブルに合わせ、旧テーブルの支払いを取り込む（#364、#365）

マイグレーション（0020〜0024）からデプロイまでの間は、古いコードが新しいテーブルに書かない。その間の変更を、デプロイの後に反映する。
既定では件数を表示するだけで、何も書き込まない。すべて 0 なら、食い違いはない。

使い方（Backend のコンテナ内で実行する。DATABASE_URL が必要）:
	python -m app.scripts.sync_people           # 件数の確認だけ（dry-run）
	python -m app.scripts.sync_people --apply   # 反映する

出力するのは件数だけで、Discord ID などは出さない。
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from app.db.connection import _connect
from app.db.membership_assignment_repository import lock_memberships
from app.db.otp_repository import fill_request_columns
from app.db.payment_import import import_old_payments
from app.db.people_repository import fetch_all_discord_ids, sync_people


def run(apply: bool) -> dict[str, int]:
	"""全員分を合わせ、変えた行の数を返す。apply が False ならロールバックする。"""
	with _connect() as conn:
		with conn.cursor() as cur:
			lock_memberships(cur)
			people = sync_people(cur, fetch_all_discord_ids(cur))
			payments = import_old_payments(cur)
			requests_filled = fill_request_columns(cur)
		if apply:
			conn.commit()
		else:
			conn.rollback()
	return {**(asdict(people) if people is not None else {}), **asdict(payments), "requests_filled": requests_filled}


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(description="people と discord_accounts を今のテーブルに合わせ、旧テーブルの支払いを取り込む（#364、#365）")
	parser.add_argument("--apply", action="store_true", help="変更を反映する（指定しなければ件数の確認だけ）")
	args = parser.parse_args(argv)
	print(json.dumps({"mode": "apply" if args.apply else "dry-run", **run(args.apply)}, indent=2))
	return 0


if __name__ == "__main__":
	sys.exit(main())
