"use client"

// 役割: アカウントの統合 (/members/merge)。Discord のアカウントを変えた人の情報を、今のアカウントにまとめる（#429）

import { useState } from "react"
import Link from "next/link"
import { CircleAlert, CircleCheck, Lock } from "lucide-react"
import { mergeAccounts, previewMerge, type FoundAccount, type MergePreview, type VerifiedBy } from "@/actions/personMerge"
import { choiceClass, FieldBadge } from "@/components/forms/FormField"
import { alertError, alertVerified, btnPrimary, btnSecondary, panel, panelTitle, textLink } from "@/components/site/siteStyles"
import { pushRolesToDiscord } from "@/lib/api/roles"
import ApplyConfirmModal from "../_components/ApplyConfirmModal"
import { pushErrorMessage } from "../_components/pushMessages"
import AccountPicker from "./_components/AccountPicker"
import { accountName, discordLabel, mergeErrorMessage } from "./_components/mergeMessages"
import MergeReview from "./_components/MergeReview"

const VERIFICATIONS: [VerifiedBy, string][] = [
  ["university_mail", "登録済みの大学メールから連絡をもらった"],
  ["student_id_card", "対面で学生証を見せてもらった"],
]

export default function MergePage() {
  const [oldAccount, setOldAccount] = useState<FoundAccount | null>(null)
  const [newAccount, setNewAccount] = useState<FoundAccount | null>(null)
  const [preview, setPreview] = useState<MergePreview | null>(null)
  const [verifiedBy, setVerifiedBy] = useState<VerifiedBy | null>(null)
  const [confirming, setConfirming] = useState<"merge" | "push" | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  // 統合は済んだが、Discord のロールの変更が終わっていない
  const [pushFailed, setPushFailed] = useState(false)

  const resetReview = () => {
    setPreview(null)
    setVerifiedBy(null)
    setError(null)
    setDone(null)
  }

  const review = async () => {
    if (!oldAccount || !newAccount) return
    resetReview()
    setBusy(true)
    const result = await previewMerge(oldAccount.discord_id, newAccount.discord_id).catch(() => ({ ok: false as const, code: null }))
    setBusy(false)
    if (result.ok) setPreview(result)
    else setError(mergeErrorMessage("preview", result.code))
  }

  const push = async (merged: string) => {
    setBusy(true)
    setError(null)
    const pushed = await pushRolesToDiscord()
    setBusy(false)
    setConfirming(null)
    setPushFailed(!pushed.ok)
    if (pushed.ok) setDone(`${merged}Discord のロールも変更しました。`)
    else setError(`${merged}${pushErrorMessage(pushed.pending)}`)
  }

  const merge = async () => {
    if (!preview || !verifiedBy) return
    setBusy(true)
    setError(null)
    const result = await mergeAccounts(preview.old.discord_id, preview.new.discord_id, preview.plan_token, verifiedBy).catch(() => ({
      ok: false as const,
      code: null,
    }))
    // 成功したときも、内容が変わっていたときも、確認した内容はもう使えない
    setPreview(null)
    setVerifiedBy(null)
    if (!result.ok) {
      setBusy(false)
      setConfirming(null)
      setError(mergeErrorMessage("merge", result.code))
      return
    }
    setOldAccount(null)
    setNewAccount(null)
    await push(`${accountName(preview.old)} さんの情報を、今のアカウントに統合しました。`)
  }

  const canMerge = preview !== null && preview.blockers.length === 0

  return (
    <>
      <div className="border-b border-amber-200 bg-amber-50 text-amber-800">
        <p className="mx-auto flex w-full max-w-4xl items-start gap-2 px-6 py-2.5 text-sm">
          <Lock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          個人情報を含む画面です。画面共有・スクリーンショットの扱いに注意してください。
        </p>
      </div>
      <main className="mx-auto flex w-full max-w-4xl flex-col gap-6 px-6 pt-10 pb-18">
        <div className="flex flex-col gap-2">
          <Link href="/members" className={`${textLink} self-start text-sm text-slate-700`}>
            会員管理に戻る
          </Link>
          <h1 className="text-3xl leading-snug font-bold">アカウントの統合</h1>
          <p className="text-sm leading-relaxed text-slate-700">
            Discord のアカウントを変えた人の会員種別・学生情報・支払いなどを、今のアカウントにまとめます。
          </p>
        </div>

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
        {pushFailed && (
          <button type="button" onClick={() => setConfirming("push")} disabled={busy} className={`${btnSecondary} self-start`}>
            Discord に反映し直す
          </button>
        )}

        <section className={`${panel} flex flex-col gap-6`} aria-labelledby="select-title">
          <h2 id="select-title" className={panelTitle}>
            1. アカウントを選ぶ
          </h2>
          <div className="flex flex-col gap-6 md:flex-row">
            <AccountPicker
              id="old-account"
              label="前のアカウント"
              hint="学生番号・氏名・Discord 名の一部か、Discord ID で探せます。サーバーを抜けた人も見つかります。"
              selected={oldAccount}
              disabled={busy}
              onSelect={(account) => {
                setOldAccount(account)
                resetReview()
              }}
            />
            <AccountPicker
              id="new-account"
              label="今のアカウント"
              hint="参加したばかりの人が見つからないときは、Discord ID で探してください。"
              selected={newAccount}
              disabled={busy}
              onSelect={(account) => {
                setNewAccount(account)
                resetReview()
              }}
            />
          </div>
          <button type="button" onClick={review} disabled={busy || !oldAccount || !newAccount} className={`${btnPrimary} self-start`}>
            {busy && !confirming ? "確認中..." : "内容を確認する"}
          </button>
        </section>

        {preview && (
          <section className={`${panel} flex flex-col gap-6`} aria-labelledby="review-title">
            <h2 id="review-title" className={panelTitle}>
              2. 内容を確認する
            </h2>
            <MergeReview preview={preview} />
            {canMerge && (
              <>
                <fieldset className="flex flex-col gap-3">
                  <legend className="mb-3 flex items-center gap-2 text-sm font-semibold">
                    本人であることを、どう確認しましたか
                    <FieldBadge kind="required" />
                  </legend>
                  {VERIFICATIONS.map(([value, label]) => (
                    <label key={value} className="flex min-h-11 items-center gap-3 text-sm">
                      <input
                        type="radio"
                        name="verified-by"
                        value={value}
                        checked={verifiedBy === value}
                        onChange={() => setVerifiedBy(value)}
                        className={choiceClass}
                      />
                      {label}
                    </label>
                  ))}
                  <p className="text-xs text-slate-600">確認の方法は、記録に残ります。確認できていないときは、統合しないでください。</p>
                </fieldset>
                <button type="button" onClick={() => setConfirming("merge")} disabled={busy || !verifiedBy} className={`${btnPrimary} self-start`}>
                  統合へ進む
                </button>
              </>
            )}
          </section>
        )}

        {confirming === "merge" && preview && (
          <ApplyConfirmModal
            title="アカウントを統合しますか？"
            description={`${accountName(preview.old)} さんの情報を、今のアカウント ${discordLabel(preview.new)} にまとめます。元に戻す操作はありません。別の人どうしを統合すると、個人情報と権限が混ざります。Discord のロールも変わります。`}
            confirmLabel="統合する"
            sending={busy}
            onClose={() => setConfirming(null)}
            onConfirm={merge}
          />
        )}
        {confirming === "push" && (
          <ApplyConfirmModal
            title="Discord に反映し直しますか？"
            description="保存済みのロールの内容を、もう一度 Discord に送信します。"
            confirmLabel="反映し直す"
            sending={busy}
            onClose={() => setConfirming(null)}
            onConfirm={() => push("")}
          />
        )}
      </main>
    </>
  )
}
