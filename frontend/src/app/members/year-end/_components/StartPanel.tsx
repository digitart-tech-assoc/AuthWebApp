"use client"

// 役割: 進級・卒業の確認の開始。締め切りを決め、確認をはさんで始める

import { useState } from "react"
import { CircleAlert } from "lucide-react"
import { startYearEnd } from "@/actions/yearEnd"
import FormField, { describedBy, inputClass } from "@/components/forms/FormField"
import ModalFrame from "@/components/site/ModalFrame"
import { alertError, btnPrimary, btnSecondary, formActions, panel, panelTitle } from "@/components/site/siteStyles"
import { startErrorMessage } from "./yearEndList"

export default function StartPanel({ fiscalYear, onStarted }: { fiscalYear: number; onStarted: () => void }) {
  // 年度の切り替えは、翌年の 3 月に行う
  const [closesOn, setClosesOn] = useState(`${fiscalYear + 1}-03-25`)
  const [confirming, setConfirming] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const start = async () => {
    setSending(true)
    setError(null)
    const result = await startYearEnd(closesOn)
    setSending(false)
    if (!result.ok) {
      setError(startErrorMessage(result.code))
      return
    }
    setConfirming(false)
    onStarted()
  }

  return (
    <section className={`${panel} flex flex-col gap-5`} aria-labelledby="start-title">
      <h2 id="start-title" className={panelTitle}>
        {fiscalYear}年度の確認を始める
      </h2>
      <p className="text-sm leading-relaxed text-slate-700">
        始めたときの会員全員を対象者として保存し、締め切りの日まで回答を受け付けます。
        同時に、全体へのお知らせと、卒業の対象者への回答ボタンを Discord に投稿します。
      </p>
      <form
        className="flex flex-col gap-4 sm:flex-row sm:items-end"
        onSubmit={(e) => {
          e.preventDefault()
          setConfirming(true)
        }}
      >
        <div className="sm:w-60">
          <FormField id="closes-on" label="回答の締め切り" required>
            <input
              id="closes-on"
              type="date"
              required
              value={closesOn}
              max={`${fiscalYear + 1}-04-30`}
              onChange={(e) => setClosesOn(e.target.value)}
              aria-describedby={describedBy("closes-on")}
              className={`${inputClass} h-11`}
            />
          </FormField>
        </div>
        <button type="submit" className={btnPrimary}>
          確認へ進む
        </button>
      </form>
      {confirming && (
        <ModalFrame labelledBy="start-confirm-title">
          <div className="flex flex-col gap-5.5 overflow-y-auto p-6">
            <h2 id="start-confirm-title" className={panelTitle}>
              {fiscalYear}年度の確認を始めますか？
            </h2>
            <p className="text-sm leading-relaxed text-slate-700">
              締め切りは {closesOn} です。会員全員に通知が届きます。始められるのは年度に 1 回だけで、始めた後は対象者と締め切りを変えられません。
            </p>
            {error && (
              <div role="alert" className={alertError}>
                <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                {error}
              </div>
            )}
            <div className={formActions}>
              <button type="button" onClick={() => setConfirming(false)} disabled={sending} className={btnSecondary}>
                キャンセル
              </button>
              <button type="button" onClick={start} disabled={sending} className={btnPrimary}>
                {sending ? "処理中..." : "確認を始める"}
              </button>
            </div>
          </div>
        </ModalFrame>
      )}
    </section>
  )
}
