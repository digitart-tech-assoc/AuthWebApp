"use client"

// 役割: 締め切った確認の回答を一括で反映する。人数を示し、確認をはさんで実行する（#358）

import { useState } from "react"
import { CircleAlert, CircleCheck } from "lucide-react"
import { applyYearEnd, type YearEndOverview } from "@/actions/yearEnd"
import ModalFrame from "@/components/site/ModalFrame"
import { alertError, alertVerified, btnPrimary, btnSecondary, formActions, panel, panelTitle } from "@/components/site/siteStyles"
import { pushRolesToDiscord } from "@/lib/api/roles"
import { applyErrorMessage, countActions } from "./yearEndList"

export default function ApplyPanel({ overview, onApplied }: { overview: YearEndOverview; onApplied: () => void }) {
  const [confirming, setConfirming] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const counts = countActions(overview.members)
  const changes = counts.obog + counts.grade_up

  // ロール管理の画面は、変更がないと Discord へ送信できないため、ここから送信する
  const push = async (applied: string) => {
    setSending(true)
    setError(null)
    const pushed = await pushRolesToDiscord()
      .then((body) => body.ok)
      .catch(() => false)
    setSending(false)
    if (pushed) setDone(`${applied}Discord のロールも変更しました。`)
    else setError(`${applied}Discord のロールの変更に失敗しました。時間をおいて「Discord に反映し直す」を押してください。`)
  }

  const apply = async () => {
    setSending(true)
    setError(null)
    const result = await applyYearEnd(overview.fiscal_year, overview.plan_token)
    if (result.ok) await push(`OB/OG への変更 ${counts.obog} 名、進級 ${counts.grade_up} 名を反映しました。`)
    else setError(applyErrorMessage(result.code))
    setSending(false)
    setConfirming(false)
    // 内容が変わっていて反映できなかったときも、最新の一覧を確認できるようにする
    onApplied()
  }

  return (
    <section className={`${panel} flex flex-col gap-5`} aria-labelledby="apply-title">
      <h2 id="apply-title" className={panelTitle}>
        回答の反映
      </h2>
      {done && (
        <div role="status" className={alertVerified}>
          <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {done}
        </div>
      )}
      {error && (
        <div role="alert" className={alertError}>
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {error}
        </div>
      )}
      <ul className="flex list-disc flex-col gap-1 pl-5 text-sm leading-relaxed text-slate-700">
        <li>OB/OG に変更: {counts.obog} 名（会員と学年のロールを外し、学部学科のロールは残します）</li>
        <li>進級: {counts.grade_up} 名（学年を 1 つ上げます）</li>
        <li>変更しない: {counts.keep} 名</li>
        <li>管理者が確認: {counts.manual} 名（自動では変えません）</li>
      </ul>
      <p className="text-sm text-slate-700">だれがどう変わるかは、下の一覧の「反映」で確認できます。</p>
      <div className="flex flex-col gap-3 sm:flex-row">
        <button type="button" onClick={() => setConfirming(true)} disabled={sending || changes === 0} className={btnPrimary}>
          反映へ進む
        </button>
        {counts.applied > 0 && (
          <button type="button" onClick={() => push("")} disabled={sending} className={btnSecondary}>
            {sending ? "処理中..." : "Discord に反映し直す"}
          </button>
        )}
      </div>
      {confirming && (
        <ModalFrame labelledBy="apply-confirm-title">
          <div className="flex flex-col gap-5.5 overflow-y-auto p-6">
            <h2 id="apply-confirm-title" className={panelTitle}>
              {overview.fiscal_year}年度の回答を反映しますか？
            </h2>
            <p className="text-sm leading-relaxed text-slate-700">
              {counts.obog} 名を OB/OG に変更し、{counts.grade_up} 名の学年を 1 つ上げます。Discord のロールも変わります。まとめて元に戻す操作はありません。
            </p>
            <div className={formActions}>
              <button type="button" onClick={() => setConfirming(false)} disabled={sending} className={btnSecondary}>
                キャンセル
              </button>
              <button type="button" onClick={apply} disabled={sending} className={btnPrimary}>
                {sending ? "処理中..." : "反映する"}
              </button>
            </div>
          </div>
        </ModalFrame>
      )}
    </section>
  )
}
