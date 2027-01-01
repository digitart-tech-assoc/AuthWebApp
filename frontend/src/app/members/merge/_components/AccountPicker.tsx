"use client"

// 役割: 統合するアカウントを、学生番号・氏名・Discord 名・Discord ID で探して選ぶ

import { useState } from "react"
import { searchMergeAccounts, type FoundAccount } from "@/actions/personMerge"
import { inputClass } from "@/components/forms/FormField"
import { btnCompact, btnSecondary } from "@/components/site/siteStyles"
import { accountName, discordLabel, membershipLabel, serverLabel } from "./mergeMessages"

type Props = {
  id: string
  label: string
  hint: string
  selected: FoundAccount | null
  disabled: boolean
  onSelect: (account: FoundAccount | null) => void
}

function AccountSummary({ account }: { account: FoundAccount }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5 text-sm text-slate-700">
      <span className="text-base font-bold break-all text-heading">{accountName(account)}</span>
      <span className="font-mono">{account.student_number ?? <span className="font-sans">学生番号なし</span>}</span>
      <span className="break-all">Discord 名: {discordLabel(account)}</span>
      <span>
        {membershipLabel(account.membership_types)} · {serverLabel(account)}
      </span>
    </div>
  )
}

export default function AccountPicker({ id, label, hint, selected, disabled, onSelect }: Props) {
  const [query, setQuery] = useState("")
  const [searching, setSearching] = useState(false)
  const [message, setMessage] = useState("")
  const [found, setFound] = useState<FoundAccount[]>([])

  const search = async (e: React.FormEvent) => {
    e.preventDefault()
    setSearching(true)
    setFound([])
    setMessage("")
    const result = await searchMergeAccounts(query).catch(() => ({ ok: false as const, code: null }))
    setSearching(false)
    if (!result.ok) {
      setMessage("検索できませんでした。時間をおいて再度お試しください。")
      return
    }
    setFound(result.accounts)
    setMessage(
      result.accounts.length === 0
        ? "見つかりません。ほかの項目で検索してください。"
        : result.truncated
          ? `多いため ${result.accounts.length} 件だけを表示しています。検索語を足して絞り込んでください。`
          : `${result.accounts.length} 件見つかりました。`,
    )
  }

  const select = (account: FoundAccount | null) => {
    setFound([])
    setMessage("")
    setQuery("")
    onSelect(account)
  }

  return (
    <div className="flex min-w-0 flex-1 flex-col gap-3">
      <h3 className="text-sm font-semibold text-slate-900">{label}</h3>
      {selected ? (
        <div className="flex items-start justify-between gap-3 rounded-lg border border-slate-900 p-4">
          <AccountSummary account={selected} />
          <button type="button" onClick={() => select(null)} disabled={disabled} aria-label={`${label}を選び直す`} className={btnCompact}>
            選び直す
          </button>
        </div>
      ) : (
        <>
          <form onSubmit={search} className="flex gap-2">
            <input
              type="search"
              autoComplete="off"
              aria-label={`${label}を検索`}
              aria-describedby={`${id}-hint`}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              minLength={2}
              maxLength={100}
              required
              className={`${inputClass} h-11`}
            />
            <button type="submit" disabled={searching || query.trim().length < 2} className={`${btnSecondary} shrink-0`}>
              {searching ? "検索中..." : "検索"}
            </button>
          </form>
          <p id={`${id}-hint`} className="text-xs text-slate-600">
            {hint}
          </p>
          <p role="status" className={message ? "text-sm text-slate-600" : "sr-only"}>
            {message}
          </p>
          {found.length > 0 && (
            <ul className="flex flex-col gap-2">
              {found.map((account) => (
                <li key={account.discord_id} className="flex items-start justify-between gap-3 rounded-lg border border-slate-300 p-4">
                  <AccountSummary account={account} />
                  <button
                    type="button"
                    onClick={() => select(account)}
                    aria-label={`${accountName(account)} を${label}に選ぶ`}
                    className={btnCompact}
                  >
                    選ぶ
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  )
}
