"use client"

// 役割: メンバー管理 (/members)。仮入会者の一覧と入会費の清算

import { useState, useCallback, useEffect } from "react"
import { CircleAlert, CircleCheck, Lock } from "lucide-react"
import {
  getPreMemberList,
  registerPaidInvitation,
  PreMember,
} from "@/actions/members"
import FormField, { inputClass } from "@/components/forms/FormField"
import ModalFrame from "@/components/site/ModalFrame"
import { alertError, alertVerified, btnCompact, btnPrimary, btnSecondary, formActions, panelTitle } from "@/components/site/siteStyles"
import { filterMembers, paginate, sortByNewest, type PaymentFilter } from "./_components/memberList"

const REGISTER_PAID_ERROR_MESSAGE = "入会費清算の登録に失敗しました。時間をおいて再度お試しください。"

const badgeBase = "inline-flex items-center gap-1 rounded-sm border px-1.5 py-0.5 text-xs font-semibold"

function PaymentBadge({ isPaid }: { isPaid: boolean }) {
  return isPaid ? (
    <span className={`${badgeBase} border-signal-line bg-signal-subtle text-lime-800`}>
      <CircleCheck className="size-3.5" aria-hidden="true" />
      支払済み
    </span>
  ) : (
    <span className={`${badgeBase} border-amber-200 bg-amber-50 text-amber-800`}>
      <CircleAlert className="size-3.5" aria-hidden="true" />
      未払い
    </span>
  )
}

/** Discord のユーザー名。表示名が別にあるときは後ろに添える */
function MemberName({ member }: { member: PreMember }) {
  return (
    <>
      {member.discord_username}
      {member.discord_display_name && member.discord_display_name !== member.discord_username && (
        <span className="ml-2 text-sm font-normal text-slate-600">({member.discord_display_name})</span>
      )}
    </>
  )
}

function IdItem({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-wrap gap-x-2">
      <dt>{label}</dt>
      <dd className="font-mono break-all">{value}</dd>
    </div>
  )
}

/** 一覧の上に並べる人数。読み込めていないあいだは「—」を出す */
function StatItem({ label, fee = false, value, caution = false }: { label: string; fee?: boolean; value: number | null; caution?: boolean }) {
  return (
    <div className="flex flex-col gap-1 px-4 py-4 sm:px-6 sm:py-5">
      <dt className="text-xs text-slate-600 sm:text-sm">
        {fee && <span className="hidden sm:inline">入会費 </span>}
        {label}
      </dt>
      <dd className="flex items-baseline gap-1.5 text-sm text-slate-700">
        <span className={`text-3xl leading-snug font-bold ${caution && value ? "text-amber-800" : "text-heading"}`}>
          {value ?? "—"}
        </span>
        名
      </dd>
    </div>
  )
}

function ErrorAlert({ children }: { children: React.ReactNode }) {
  return (
    <div role="alert" className={alertError}>
      <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      {children}
    </div>
  )
}

export default function MembersPage() {
  const [members, setMembers] = useState<PreMember[]>([])
  const [loading, setLoading] = useState(true)
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState("")
  const [paymentFilter, setPaymentFilter] = useState<PaymentFilter>("all")
  const [page, setPage] = useState(1)
  const [selectedMember, setSelectedMember] = useState<PreMember | null>(null)
  const [noteInput, setNoteInput] = useState("")
  const [actionLoading, setActionLoading] = useState(false)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)

  // Fetch pre-member list
  const loadMembers = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await getPreMemberList()
      setMembers(sortByNewest(result))
      setLoaded(true)
    } catch {
      // Backend のエラー文言は表示せず、固定文言を使う
      setError("仮入会者一覧の取得に失敗しました。時間をおいて再度お試しください。")
    } finally {
      setLoading(false)
    }
  }, [])

  // Load members on mount
  useEffect(() => {
    loadMembers()
  }, [loadMembers])

  // Register paid invitation
  const handleRegisterPaid = async (member: PreMember) => {
    setActionLoading(true)
    setError(null)
    try {
      const result = await registerPaidInvitation(member.discord_id, noteInput)
      if (result.ok) {
        setSuccessMessage("入会費清算を完了しました")
        setTimeout(() => {
          setSelectedMember(null)
          setNoteInput("")
          setSuccessMessage(null)
        }, 1000)
      } else {
        setError(REGISTER_PAID_ERROR_MESSAGE)
      }
    } catch {
      setError(REGISTER_PAID_ERROR_MESSAGE)
    } finally {
      setActionLoading(false)
    }
  }

  const registerFailed = error === REGISTER_PAID_ERROR_MESSAGE
  const paidCount = members.filter((member) => member.is_paid).length
  // 検索と絞り込みは、読み込んだ一覧に対して画面の中だけで行う（API は変えない）
  const filtered = filterMembers(members, searchQuery, paymentFilter)
  const { rows, page: currentPage, pageCount, from, to } = paginate(filtered, page)

  return (
    <>
      <div className="border-b border-amber-200 bg-amber-50 text-amber-800">
        <p className="mx-auto flex w-full max-w-6xl items-start gap-2 px-6 py-2.5 text-sm">
          <Lock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          個人情報を含む画面です。画面共有・スクリーンショットの扱いに注意してください。
        </p>
      </div>
      <main className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-6 pt-10 pb-18">
        <div className="flex flex-col gap-2">
          <h1 className="text-3xl leading-snug font-bold">メンバー管理</h1>
          <p className="text-body text-slate-700">仮入会者の一覧と入会費の支払い状況</p>
        </div>

        <dl className="grid grid-cols-3 divide-x divide-slate-200 rounded-lg border border-slate-200 bg-white">
          <StatItem label="仮入会" value={loaded ? members.length : null} />
          <StatItem label="支払済み" fee value={loaded ? paidCount : null} />
          <StatItem label="未払い" fee value={loaded ? members.length - paidCount : null} caution />
        </dl>

        {/* 清算のエラーは、モーダルを開いているあいだはモーダルの中に出す */}
        {error && !(selectedMember && registerFailed) && <ErrorAlert>{error}</ErrorAlert>}

        <section className="min-w-0 overflow-hidden rounded-lg border border-slate-200 bg-white" aria-label="仮入会者の一覧">
          <div className="flex flex-col gap-3 p-4 sm:flex-row sm:p-5">
            <div className="flex min-w-0 flex-1 flex-col gap-1.5">
              <label htmlFor="member-search" className="text-xs font-semibold text-slate-700">
                検索
              </label>
              <input
                id="member-search"
                type="search"
                placeholder="Discord 名・Discord ID"
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.target.value)
                  setPage(1)
                }}
                className={`${inputClass} h-11`}
              />
            </div>
            <div className="flex flex-col gap-1.5 sm:w-36">
              <label htmlFor="member-payment" className="text-xs font-semibold text-slate-700">
                入会費
              </label>
              <select
                id="member-payment"
                value={paymentFilter}
                onChange={(e) => {
                  setPaymentFilter(e.target.value as PaymentFilter)
                  setPage(1)
                }}
                className={`${inputClass} h-11 cursor-pointer`}
              >
                <option value="all">すべて</option>
                <option value="unpaid">未払い</option>
                <option value="paid">支払済み</option>
              </select>
            </div>
          </div>

          {/* 一覧性を優先し、管理者が判断に使う項目（名前・Discord ID・仮入会日・支払い状態）だけを表に出す。
              Supabase ID と User ID は見ても判断に使えないため表示しない。
              狭い画面では Discord ID と仮入会日の列を省く（Discord ID は清算のモーダルで確かめられる） */}
          {rows.length > 0 ? (
            <table className="w-full border-t border-slate-200 text-left text-sm">
              <caption className="sr-only">仮入会者の一覧</caption>
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-700">
                <tr>
                  <th scope="col" className="py-3.5 pr-3 pl-4 font-semibold sm:pl-5">
                    メンバー
                  </th>
                  <th scope="col" className="hidden px-3 py-3.5 font-semibold md:table-cell">
                    Discord ID
                  </th>
                  <th scope="col" className="hidden px-3 py-3.5 font-semibold sm:table-cell">
                    仮入会日
                  </th>
                  <th scope="col" className="px-3 py-3.5 font-semibold">
                    入会費
                  </th>
                  <th scope="col" className="py-3.5 pr-4 pl-3 text-right font-semibold sm:pr-5">
                    操作
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {rows.map((member) => (
                  <tr key={member.discord_id} className="h-14">
                    <td className="py-2 pr-3 pl-4 sm:pl-5">
                      <span className="font-semibold break-all text-slate-900">{member.discord_username || "—"}</span>
                      {member.discord_display_name && member.discord_display_name !== member.discord_username && (
                        <span className="block text-xs break-all text-slate-600 lg:ml-2 lg:inline">
                          {member.discord_display_name}
                        </span>
                      )}
                    </td>
                    <td className="hidden px-3 py-2 font-mono text-slate-700 md:table-cell">{member.discord_id}</td>
                    <td className="hidden px-3 py-2 font-mono whitespace-nowrap text-slate-700 sm:table-cell">
                      {member.assigned_at ? (
                        <time dateTime={member.assigned_at} title={new Date(member.assigned_at).toLocaleString("ja-JP")}>
                          {/* sv-SE は YYYY-MM-DD の形になる */}
                          {new Date(member.assigned_at).toLocaleDateString("sv-SE")}
                        </time>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      <PaymentBadge isPaid={member.is_paid} />
                    </td>
                    <td className="py-2 pr-4 pl-3 text-right sm:pr-5">
                      {!member.is_paid && (
                        <button
                          type="button"
                          onClick={() => {
                            if (registerFailed) setError(null)
                            setSelectedMember(member)
                          }}
                          aria-label={`${member.discord_username ?? member.discord_id} の支払いを記録`}
                          className={btnCompact}
                        >
                          {/* 狭い画面では、名前の列の幅を確保するため短くする */}
                          <span className="hidden sm:inline">支払いを</span>記録
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="border-t border-slate-200 px-6 py-10 text-center text-sm text-slate-600">
              {loading
                ? "読み込み中..."
                : !loaded
                  ? "一覧を表示できません"
                  : members.length > 0
                    ? "条件に合うメンバーがいません"
                    : "仮入会者がいません"}
            </p>
          )}

          {loaded && (
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 px-4 py-3 sm:px-5">
              <p className="text-sm text-slate-600" role="status">
                {filtered.length > 0 ? `${filtered.length} 件中 ${from}–${to} 件を表示` : "0 件"}
              </p>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setPage(currentPage - 1)}
                  disabled={currentPage <= 1}
                  className={btnSecondary}
                >
                  前へ
                </button>
                <button
                  type="button"
                  onClick={() => setPage(currentPage + 1)}
                  disabled={currentPage >= pageCount}
                  className={btnSecondary}
                >
                  次へ
                </button>
              </div>
            </div>
          )}
        </section>

        {/* Modal for member actions */}
        {selectedMember && (
          <ModalFrame labelledBy="settle-title">
            <div className="flex flex-col gap-5.5 overflow-y-auto p-6">
              <div className="flex flex-col gap-1">
                <h2 id="settle-title" className={panelTitle}>
                  入会費清算
                </h2>
                {selectedMember.discord_username && (
                  <p className="text-body font-bold break-all">
                    <MemberName member={selectedMember} />
                  </p>
                )}
                <dl className="text-xs text-slate-600">
                  <IdItem label="Discord ID" value={selectedMember.discord_id} />
                </dl>
              </div>

              {successMessage && (
                <div role="status" className={alertVerified}>
                  <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                  {successMessage}
                </div>
              )}
              {registerFailed && <ErrorAlert>{error}</ErrorAlert>}

              <FormField id="settle-note" label="メモ">
                <textarea
                  id="settle-note"
                  value={noteInput}
                  onChange={(e) => setNoteInput(e.target.value)}
                  placeholder="入会費支払い方法など"
                  className={`${inputClass} resize-y py-2.5`}
                  rows={3}
                />
              </FormField>

              <div className={formActions}>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedMember(null)
                    setNoteInput("")
                  }}
                  className={btnSecondary}
                >
                  キャンセル
                </button>
                <button
                  type="button"
                  onClick={() => handleRegisterPaid(selectedMember)}
                  disabled={actionLoading}
                  className={btnPrimary}
                >
                  {actionLoading ? "処理中..." : "入会費清算"}
                </button>
              </div>
            </div>
          </ModalFrame>
        )}
      </main>
    </>
  )
}
