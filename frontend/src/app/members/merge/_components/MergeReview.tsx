// 役割: 統合の内容の確認。2 つのアカウントを並べ、引き継ぐ記録・取り消しになる支払い・中止になる理由を示す

import { CircleAlert, TriangleAlert } from "lucide-react"
import type { MergeAccount, MergePayment, MergePreview } from "@/actions/personMerge"
import { alertCaution, alertError } from "@/components/site/siteStyles"
import { formatDate } from "../../_components/memberList"
import { blockerMessage, differs, discordLabel, membershipLabel, recordLabels } from "./mergeMessages"

function paymentText(payment: MergePayment): string {
  return `${formatDate(payment.recorded_at)} に記録した支払い${payment.note ? `（メモ: ${payment.note}）` : ""}`
}

const ROWS: { label: string; value: (account: MergeAccount) => string | null; mono?: boolean; mustMatch?: boolean }[] = [
  { label: "氏名", value: (a) => a.name, mustMatch: true },
  { label: "学生番号", value: (a) => a.student_number, mono: true, mustMatch: true },
  { label: "Discord 名", value: discordLabel },
  { label: "Discord ID", value: (a) => a.discord_id, mono: true },
  { label: "会員種別", value: (a) => membershipLabel(a.membership_types) },
]

export default function MergeReview({ preview }: { preview: MergePreview }) {
  const mismatched = ROWS.filter((row) => row.mustMatch && differs(row.value(preview.old), row.value(preview.new)))
  const records = recordLabels(preview.records)

  return (
    <div className="flex flex-col gap-5">
      {preview.blockers.length > 0 && (
        <div role="alert" className={alertError}>
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <div className="flex flex-col gap-1">
            <p>このままでは統合できません。</p>
            <ul className="flex list-disc flex-col gap-1 pl-5">
              {preview.blockers.map(({ code }) => (
                <li key={code}>{blockerMessage(code)}</li>
              ))}
            </ul>
          </div>
        </div>
      )}
      {mismatched.length > 0 && (
        <div role="alert" className={alertCaution}>
          <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <p>
            <strong>{mismatched.map((row) => row.label).join("と")}が違います。</strong>
            別の人ではないか、本人に確認してください。
          </p>
        </div>
      )}
      <table className="w-full table-fixed border-y border-slate-200 text-left text-sm">
        <caption className="sr-only">前のアカウントと今のアカウントの比較</caption>
        <thead className="bg-slate-50 text-xs text-slate-700">
          <tr>
            <th scope="col" className="w-24 px-2 py-3 font-semibold sm:w-32 sm:px-3">
              <span className="sr-only">項目</span>
            </th>
            <th scope="col" className="px-2 py-3 font-semibold sm:px-3">
              前のアカウント
            </th>
            <th scope="col" className="px-2 py-3 font-semibold sm:px-3">
              今のアカウント
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-200">
          {ROWS.map((row) => (
            <tr key={row.label} className={mismatched.includes(row) ? "bg-amber-50" : undefined}>
              <th scope="row" className="px-2 py-2.5 align-top font-normal text-slate-600 sm:px-3">
                {row.label}
              </th>
              {[preview.old, preview.new].map((account) => (
                <td key={account.discord_id} className={`px-2 py-2.5 align-top break-all text-slate-900 sm:px-3 ${row.mono ? "font-mono" : ""}`}>
                  {row.value(account) ?? "—"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {preview.blockers.length === 0 && (
        <>
          <div className="flex flex-col gap-2 text-sm leading-relaxed text-slate-700">
            <h3 className="font-semibold text-slate-900">統合した後</h3>
            <ul className="flex list-disc flex-col gap-1 pl-5">
              <li>
                今のアカウントの会員種別: {preview.membership_type ? membershipLabel([preview.membership_type]) : "なし"}
              </li>
              <li>今のアカウントにまとめる記録: {records.join("、") || "なし"}</li>
              <li>前のアカウントのロールを、今のアカウントに移します（admin など、Discord で直接付けるロールは移しません）</li>
              <li>前のアカウントは、サーバーに戻っても会員になりません</li>
            </ul>
          </div>
          {preview.kept_payment && preview.voided_payment && (
            <div className={alertCaution}>
              <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <div className="flex flex-col gap-1">
                <p>
                  <strong>両方のアカウントに、入会費の支払いがあります。</strong>
                  二重に受け取っていた場合は、返金が必要か確認してください。
                </p>
                <ul className="list-disc pl-5 break-all">
                  <li>残す: {paymentText(preview.kept_payment)}</li>
                  <li>取り消し済みにする: {paymentText(preview.voided_payment)}</li>
                </ul>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
