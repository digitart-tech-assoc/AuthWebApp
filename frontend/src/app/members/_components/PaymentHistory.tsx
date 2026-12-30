"use client"

// 役割: 入会費の支払いの記録と取り消しの履歴

import type { PaymentHistoryItem } from "@/actions/members"
import { formatDateTime } from "./memberList"

export default function PaymentHistory({ history }: { history: PaymentHistoryItem[] }) {
  return (
    <section className="flex flex-col gap-2" aria-labelledby="payment-history-title">
      <h3 id="payment-history-title" className="text-sm font-semibold">
        支払いの履歴
      </h3>
      {history.length === 0 ? (
        <p className="text-sm text-slate-600">履歴はありません。履歴を残し始める前の記録は表示されません。</p>
      ) : (
        <ol className="divide-y divide-slate-200 border-y border-slate-200 text-sm">
          {history.map((item) => (
            <li key={`${item.occurred_at}-${item.action}`} className="flex flex-col gap-1 py-2.5">
              <p className="flex flex-wrap gap-x-3 text-slate-900">
                <span className="font-semibold">{item.action === "canceled" ? "取り消し" : "記録"}</span>
                <span className="font-mono">{formatDateTime(item.occurred_at)}</span>
                <span className="break-all">{item.actor_name ?? "名前を取得できない管理者"}</span>
              </p>
              {item.action === "canceled" && <p className="break-all text-slate-700">理由: {item.reason}</p>}
              {item.action === "recorded" && item.note && <p className="break-all text-slate-700">メモ: {item.note}</p>}
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
