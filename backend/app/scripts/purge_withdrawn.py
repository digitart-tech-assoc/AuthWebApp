"""役割: 退会・失効した人の情報を、プライバシーポリシーの期限に合わせて消す（#428）

退会・失効から 14 日たった人の登録情報を消し、保存期限（退会した年度の 4 年後の年度末）を過ぎた人は Discord ID も消す。
既定では件数を表示するだけで、何も消さない。消した情報は元に戻せない。

使い方（Backend のコンテナ内で実行する。DATABASE_URL が必要）:
	python -m app.scripts.purge_withdrawn                          # 件数の確認だけ（dry-run）
	python -m app.scripts.purge_withdrawn --apply                  # 消す
	python -m app.scripts.purge_withdrawn --discord-id <ID>        # 本人の申し出があった人（--apply を付けると消す）
申請（join_requests）を消すときは、匿名の集計を保存してから --summary-saved も付ける（docs/analytics/retention.md）。

出力するのは件数と Discord ID だけで、氏名などは出さない。1 人ずつ確定し、失敗した人がいても次の人に進む。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Callable
from typing import Any

from app.db.connection import _connect, retry_on_deadlock
from app.db.membership_assignment_repository import lock_memberships
from app.db.purge_repository import (
	STATUS_HAS_MEMBERSHIP,
	STATUS_IN_SERVER,
	STATUS_PURGED,
	STATUS_SKIPPED,
	PurgeResult,
	PurgeTargets,
	fetch_purge_targets,
	purge_account,
	purge_by_request,
	purge_person,
)
from app.scripts import sync_people

REFUSALS = {
	STATUS_HAS_MEMBERSHIP: "会員種別が残っています。先に /roles でロールを外してください",
	STATUS_IN_SERVER: "サーバーに残っています。サーバーから外し、「Discord から同期」を実行してからやり直してください",
	STATUS_SKIPPED: "処理中にアカウントの情報が変わりました。やり直してください",
}


@retry_on_deadlock
def _purge_one(apply: bool, purge: Callable[[Any, Any], PurgeResult], target: Any) -> PurgeResult:
	with _connect() as conn:
		with conn.cursor() as cur:
			lock_memberships(cur)
			result = purge(cur, target)
		if apply:
			conn.commit()
		else:
			conn.rollback()
	return result


def _fetch_targets() -> PurgeTargets:
	with _connect() as conn:
		with conn.cursor() as cur:
			return fetch_purge_targets(cur)


def run(apply: bool) -> dict[str, Any]:
	"""期限になった人をすべて処理し、件数を返す。apply が False なら 1 人ずつロールバックする。"""
	targets = _fetch_targets()
	counts: Counter[str] = Counter()
	statuses: Counter[str] = Counter()
	has_membership: list[str] = []
	in_server: list[str] = []
	errors: Counter[str] = Counter()
	units = [(purge_person, person_id) for person_id in targets.person_ids]
	units += [(purge_account, discord_id) for discord_id in targets.account_ids]
	for purge, target in units:
		try:
			result = _purge_one(apply, purge, target)
		except Exception as e:
			# 例外の文には行の値が入りうるため、種類だけを出す
			errors[type(e).__name__] += 1
			continue
		statuses[result.status] += 1
		counts.update(result.counts)
		in_server += result.in_server_ids
		if result.status == STATUS_HAS_MEMBERSHIP:
			has_membership += result.discord_ids
	return {
		"people": len(targets.person_ids),
		"accounts_without_person": len(targets.account_ids),
		"waiting": targets.waiting,
		"purged": statuses[STATUS_PURGED],
		"changed": statuses[STATUS_SKIPPED],
		"rows": dict(sorted(counts.items())),
		"still_in_server": in_server,
		"has_membership": has_membership,
		"errors": dict(errors),
	}


def run_by_request(apply: bool, discord_id: str) -> dict[str, Any]:
	"""本人の申し出があった 1 人を処理する。消せないときは、理由を error に入れて返す。"""
	try:
		result = _purge_one(apply, purge_by_request, discord_id)
	except Exception as e:
		return {"error": type(e).__name__, "rows": {}}
	output: dict[str, Any] = {"accounts": result.discord_ids, "rows": dict(sorted(result.counts.items()))}
	if result.status != STATUS_PURGED:
		output["error"] = REFUSALS[result.status]
	elif not result.counts:
		output["error"] = "この Discord ID の情報はありません"
	return output


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(description="退会・失効した人の情報を、プライバシーポリシーの期限に合わせて消す（#428）")
	parser.add_argument("--apply", action="store_true", help="消す（指定しなければ件数の確認だけ。消した情報は戻せない）")
	parser.add_argument("--summary-saved", action="store_true", help="申請の匿名の集計を保存した（docs/analytics/retention.md）")
	parser.add_argument("--discord-id", help="本人から削除の申し出があった人。期限を待たずに Discord ID まで消す")
	args = parser.parse_args(argv)

	def execute(apply: bool) -> dict[str, Any]:
		return run(apply) if args.discord_id is None else run_by_request(apply, args.discord_id)

	def report(mode: str, output: dict[str, Any]) -> int:
		print(json.dumps({"mode": mode, **output}, ensure_ascii=False, indent=2))
		return 1 if output.get("error") or output.get("errors") else 0

	# 支払いを取り込む前に旧テーブルの行を消すと、支払いの記録が失われる
	if any(sync_people.run(apply=False).values()):
		return report("refused", {"error": "先に python -m app.scripts.sync_people --apply を実行してください"})
	if not args.apply:
		return report("dry-run", execute(apply=False))
	if not args.summary_saved:
		preview = execute(apply=False)
		# 確認に失敗した人の申請は rows に入らないため、消す申請がないとは判断できない
		if preview.get("error") or preview.get("errors"):
			return report("refused", {
				**preview, "error": preview.get("error") or "事前の確認に失敗した人がいるため、何も消していません。もう一度実行してください",
			})
		if preview["rows"].get("join_requests"):
			return report("refused", {
				"error": "申請を消す前に、匿名の集計を保存し、--summary-saved を付けてください（docs/analytics/retention.md）",
				"join_requests": preview["rows"]["join_requests"],
			})
	return report("apply", execute(apply=True))


if __name__ == "__main__":
	sys.exit(main())
