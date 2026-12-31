"""役割: 旧テーブル（paid_invitations）の支払いのうち、まだ payments にないものを取り込む（#365）

マイグレーション（0021）からデプロイまでの間は、古いコードが paid_invitations だけに書く。その間の記録と取り消しを反映する。
app.scripts.sync_people から呼ぶ。paid_invitations と一緒に、#370 で削除する。

取り込んだ行の ID は元の行の ID から決めるため、何度実行しても、取り消した支払いや別の人に移した支払いは増えない。
新しいコードの取り消しは、監査ログの before に payment_id があることで見分け、対象にしない。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.db.people_repository import ensure_person

# 古いコードの取り消しのうち、payments に反映していないもの
_PENDING_VOIDS = """
	SELECT l.id, l.target_id, l.occurred_at, COALESCE(l.actor_discord_id, l.actor_sub) AS voided_by,
		l.before->>'note' AS note, l.before->>'assigned_by' AS recorded_by, l.after->>'reason' AS reason,
		COALESCE((l.before->>'assigned_at')::timestamptz, l.occurred_at) AS recorded_at
	FROM role_audit_logs l
	WHERE l.target_type = 'paid_invitation' AND l.action = 'delete' AND l.before->>'payment_id' IS NULL
		AND NOT EXISTS (
			SELECT 1 FROM payments p WHERE p.voided_at = l.occurred_at
				AND p.recorded_at = COALESCE((l.before->>'assigned_at')::timestamptz, l.occurred_at)
		)
"""


@dataclass(frozen=True)
class PaymentImportResult:
	"""取り込んだ行の数。"""

	payments_added: int
	payments_voided: int


def import_old_payments(cur: Any) -> PaymentImportResult:
	"""呼び出し元のトランザクションで、旧テーブルの記録と取り消しを payments に取り込む。"""
	cur.execute(
		f"""
		SELECT discord_id FROM paid_invitations o WHERE NOT EXISTS (SELECT 1 FROM payments p WHERE p.id = md5(o.id)::uuid)
		UNION SELECT target_id FROM ({_PENDING_VOIDS}) AS v
		ORDER BY 1
		"""
	)
	for (discord_id,) in cur.fetchall():
		ensure_person(cur, discord_id)

	# 取り込んだ後に、古いコードで取り消された支払い
	cur.execute(
		f"""
		UPDATE payments p SET voided_at = v.occurred_at, voided_by = v.voided_by, void_reason = v.reason
		FROM ({_PENDING_VOIDS}) AS v JOIN discord_accounts a ON a.discord_id = v.target_id
		WHERE p.person_id = a.person_id AND p.voided_at IS NULL AND p.recorded_at = v.recorded_at
		"""
	)
	voided = cur.rowcount
	# 取り込む前に、記録と取り消しの両方が済んでいた支払い
	cur.execute(
		f"""
		INSERT INTO payments (id, person_id, note, recorded_by, recorded_at, voided_by, voided_at, void_reason)
		SELECT md5(v.id)::uuid, a.person_id, v.note, v.recorded_by, v.recorded_at, v.voided_by, v.occurred_at, v.reason
		FROM ({_PENDING_VOIDS}) AS v JOIN discord_accounts a ON a.discord_id = v.target_id
		"""
	)
	added = cur.rowcount
	# 同じ人に有効な支払いが 2 件以上になるときは、最初の 1 件だけを有効にする
	cur.execute(
		"""
		INSERT INTO payments (id, person_id, note, recorded_by, recorded_at, voided_at, void_reason)
		SELECT id, person_id, note, assigned_by, recorded_at,
			CASE WHEN duplicated THEN now() END,
			CASE WHEN duplicated THEN '同じ人の支払いが重複していたため（#365 の移行）' END
		FROM (
			SELECT s.*, row_number() OVER (PARTITION BY s.person_id ORDER BY s.recorded_at, s.id) > 1
				OR EXISTS (SELECT 1 FROM payments p WHERE p.person_id = s.person_id AND p.voided_at IS NULL) AS duplicated
			FROM (
				SELECT md5(o.id)::uuid AS id, a.person_id, o.note, o.assigned_by,
					COALESCE(o.assigned_at, o.created_at, now()) AS recorded_at
				FROM paid_invitations o JOIN discord_accounts a ON a.discord_id = o.discord_id
				WHERE NOT EXISTS (SELECT 1 FROM payments p WHERE p.id = md5(o.id)::uuid)
			) AS s
		) AS pending
		"""
	)
	return PaymentImportResult(added + cur.rowcount, voided)
