"use client"

// 役割: 支払済みの人と本入会を終えた人の詳細と履歴。記録した管理者は、理由を入力して記録を取り消せる

import { useState } from "react"
import { CircleAlert, CircleCheck } from "lucide-react"
import { cancelPaidInvitation, type PaymentHistoryData, type PreMember } from "@/actions/members"
import FormField, { describedBy, inputClass } from "@/components/forms/FormField"
import ModalFrame from "@/components/site/ModalFrame"
import { alertError, alertVerified, btnDanger, btnSecondary, formActions, panelTitle } from "@/components/site/siteStyles"
import { MemberDetail } from "./MemberInfo"
import PaymentHistory from "./PaymentHistory"
import { cancelErrorMessage, FREE_TEXT_NOTICE, REASON_MAX_LENGTH } from "./paymentMessages"

type Props = {
  member: PreMember
  /** 読み込み中は undefined、取得できなかったときは null */
  payment: PaymentHistoryData | null | undefined
  onClose: () => void
  onCanceled: () => void
}

export default function PaidMemberModal({ member, payment, onClose, onCanceled }: Props) {
  const [canceling, setCanceling] = useState(false)
  const [reason, setReason] = useState("")
  const [status, setStatus] = useState<"idle" | "sending" | "done">("idle")
  const [error, setError] = useState<string | null>(null)

  const cancel = async () => {
    setStatus("sending")
    setError(null)
    const result = await cancelPaidInvitation(member.discord_id, reason).catch(() => ({ ok: false as const, code: null }))
    if (!result.ok) {
      setStatus("idle")
      setError(cancelErrorMessage(result.code))
      return
    }
    setStatus("done")
    onCanceled()
    setTimeout(onClose, 1000)
  }

  if (canceling) {
    return (
      <ModalFrame labelledBy="cancel-title">
        <div className="flex flex-col gap-5.5 overflow-y-auto p-6">
          <h2 id="cancel-title" className={panelTitle}>
            支払いの記録を取り消す
          </h2>
          <p className="text-sm leading-relaxed text-slate-700">
            この人の入会費は「未払い」に戻り、本入会に進めなくなります。取り消したことと理由は、履歴に残ります。
          </p>
          <MemberDetail member={member} />
          {status === "done" && (
            <div role="status" className={alertVerified}>
              <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              支払いの記録を取り消しました
            </div>
          )}
          {error && (
            <div role="alert" className={alertError}>
              <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              {error}
            </div>
          )}
          <FormField id="cancel-reason" label="取り消しの理由" required hint={FREE_TEXT_NOTICE}>
            <textarea
              id="cancel-reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              maxLength={REASON_MAX_LENGTH}
              rows={3}
              required
              aria-describedby={describedBy("cancel-reason")}
              className={`${inputClass} resize-y py-2.5`}
            />
          </FormField>
          <div className={formActions}>
            <button type="button" onClick={() => setCanceling(false)} disabled={status !== "idle"} className={btnSecondary}>
              戻る
            </button>
            <button type="button" onClick={cancel} disabled={status !== "idle" || reason.trim() === ""} className={btnDanger}>
              {status === "sending" ? "処理中..." : "記録を取り消す"}
            </button>
          </div>
        </div>
      </ModalFrame>
    )
  }

  return (
    <ModalFrame labelledBy="detail-title" onBackdropClick={onClose}>
      <div className="flex flex-col gap-5.5 overflow-y-auto p-6">
        <h2 id="detail-title" className={panelTitle}>
          会員の詳細
        </h2>
        <MemberDetail member={member} />
        {payment ? (
          <PaymentHistory history={payment.history} />
        ) : (
          <p className="text-sm text-slate-600" role="status">
            {payment === undefined ? "支払いの履歴を読み込み中..." : "支払いの履歴を取得できませんでした。時間をおいて開き直してください。"}
          </p>
        )}
        <div className={payment?.can_cancel ? formActions : "flex justify-end"}>
          {payment?.can_cancel && (
            <button type="button" onClick={() => setCanceling(true)} className={btnDanger}>
              記録を取り消す
            </button>
          )}
          <button type="button" onClick={onClose} className={btnSecondary}>
            閉じる
          </button>
        </div>
      </div>
    </ModalFrame>
  )
}
