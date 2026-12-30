"use client"

// 役割: 入会費の受付。支払う人を学生番号・氏名・Discord 名で探し、カードから支払いを記録する

import { useState } from "react"
import type { PreMember } from "@/actions/members"
import { inputClass } from "@/components/forms/FormField"
import { btnPrimary, btnSecondary, panel, panelTitle } from "@/components/site/siteStyles"
import { PaymentBadge } from "./MemberInfo"
import { discordName, formTypeLabel, memberName, paymentStatus, searchMembers } from "./memberList"

/** カードで出す人数。多いときは検索語を足してもらう */
const MAX_CARDS = 6

function MemberCard({ member, onSelect }: { member: PreMember; onSelect: (member: PreMember) => void }) {
  const name = memberName(member) || "名前を取得できないメンバー"
  const status = paymentStatus(member)
  const action = status === "unpaid" ? "支払いを記録" : "詳細"
  return (
    <li className="flex flex-col gap-4 rounded-lg border border-slate-300 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5">
      <div className="flex min-w-0 flex-col gap-1.5">
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <span className="text-xl leading-snug font-bold break-all text-heading">{name}</span>
          {status && <PaymentBadge member={member} />}
        </p>
        <p className="font-mono text-lg text-slate-900">
          {member.student_number ?? <span className="font-sans text-sm text-slate-600">学生番号なし</span>}
        </p>
        <p className="text-sm break-all text-slate-600">
          {member.name ? [`Discord 名: ${discordName(member) || "—"}`, formTypeLabel(member)].filter(Boolean).join(" · ") : "申請と結び付いていないため、Discord 名で表示しています"}
        </p>
      </div>
      <button
        type="button"
        onClick={() => onSelect(member)}
        aria-label={`${name} の${action}`}
        className={`${status === "unpaid" ? btnPrimary : btnSecondary} shrink-0`}
      >
        {action}
      </button>
    </li>
  )
}

export default function ReceptionSearch({ members, loaded, onSelect }: { members: PreMember[]; loaded: boolean; onSelect: (member: PreMember) => void }) {
  const [query, setQuery] = useState("")
  const searching = query.trim() !== ""
  const found = searching ? searchMembers(members, query) : []

  return (
    <section className={`${panel} flex flex-col gap-5`} aria-labelledby="reception-title">
      <h2 id="reception-title" className={panelTitle}>
        入会費の受付
      </h2>
      <div className="flex flex-col gap-2">
        <label htmlFor="member-search" className="text-sm font-semibold text-slate-900">
          支払う人を検索
        </label>
        <input
          id="member-search"
          type="search"
          autoComplete="off"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          aria-describedby="member-search-hint"
          className={`${inputClass} h-14 text-lg`}
        />
        <p id="member-search-hint" className="text-xs text-slate-600">
          学生番号・氏名・Discord 名の一部で探せます。
        </p>
      </div>
      <p role="status" className={searching ? "text-sm text-slate-600" : "sr-only"}>
        {searching &&
          (!loaded
            ? "一覧を読み込むと、結果が表示されます。"
            : found.length === 0
            ? "見つかりません。学生番号で見つからないときは、氏名か Discord 名で検索してください。"
            : `${found.length} 件${found.length > MAX_CARDS ? `のうち ${MAX_CARDS} 件を表示しています。検索語を足して絞り込んでください` : "見つかりました"}`)}
      </p>
      {found.length > 0 && (
        <ul className="flex flex-col gap-3">
          {found.slice(0, MAX_CARDS).map((member) => (
            <MemberCard key={member.discord_id} member={member} onSelect={onSelect} />
          ))}
        </ul>
      )}
    </section>
  )
}
