"use client"

// 役割: 会員管理・入会費照合 (/members)。仮入会者と今年度の入会者の一覧、入会費の清算

import { useState, useCallback, useEffect } from "react"
import Link from "next/link"
import PendingLeaves from "./_components/PendingLeaves"
import { CircleAlert, CircleCheck, Lock } from "lucide-react"
import {
  getPreMemberList,
  registerPaidInvitation,
  PreMember,
} from "@/actions/members"
import FormField, { choiceClass, inputClass } from "@/components/forms/FormField"
import ModalFrame from "@/components/site/ModalFrame"
import { alertError, alertVerified, btnCompact, btnPrimary, btnSecondary, formActions, panelTitle } from "@/components/site/siteStyles"
import { discordName, exportTargetsOf, filterMembers, fiscalYear, formatDate, formTypeLabel, JOIN_STATUS_LABELS, memberName, NO_FILTERS, paginate, PAYMENT_LABELS, paymentStatus, sortByNewest, toCsv, type MemberFilters } from "./_components/memberList"
import { settlePayment } from "./_components/settlePayment"

const REGISTER_PAID_ERROR_MESSAGE = "入会費清算の登録に失敗しました。時間をおいて再度お試しください。"

const badgeBase = "inline-flex items-center rounded-sm border px-2 py-0.5 text-xs font-semibold"
const badgeNeutral = `${badgeBase} border-slate-300 bg-white text-slate-700`
const badgeVerified = `${badgeBase} border-signal-line bg-signal-subtle text-lime-800`

function PaymentBadge({ member }: { member: PreMember }) {
  const status = paymentStatus(member)
  if (!status) return "—"
  return <span className={status === "paid" ? badgeVerified : badgeNeutral}>{PAYMENT_LABELS[status]}</span>
}

function JoinBadge({ status }: { status: PreMember["join_status"] }) {
  return <span className={status === "completed" ? badgeVerified : badgeNeutral}>{JOIN_STATUS_LABELS[status]}</span>
}

function FilterSelect<T extends string>({
  id,
  label,
  value,
  options,
  onChange,
}: {
  id: string
  label: string
  value: T
  options: readonly (readonly [T, string])[]
  onChange: (value: T) => void
}) {
  return (
    <div className="flex min-w-0 flex-1 flex-col gap-1.5 lg:w-36 lg:flex-none">
      <label htmlFor={id} className="text-xs font-semibold text-slate-700">
        {label}
      </label>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value as T)} className={`${inputClass} h-11 cursor-pointer`}>
        {options.map(([optionValue, text]) => (
          <option key={optionValue} value={optionValue}>
            {text}
          </option>
        ))}
      </select>
    </div>
  )
}

function DetailItem({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-4 py-2.5">
      <dt className="w-32 shrink-0 text-slate-600">{label}</dt>
      <dd className="min-w-0 break-all text-slate-900">{children}</dd>
    </div>
  )
}

/** 人の取り違えを防ぐため、一覧に出していないユーザー名と Discord ID もモーダルで示す */
function MemberDetail({ member }: { member: PreMember }) {
  return (
    <dl className="divide-y divide-slate-200 border-y border-slate-200 text-sm">
      <DetailItem label="氏名">{member.name ?? "—"}</DetailItem>
      <DetailItem label="学生番号">
        <span className="font-mono">{member.student_number ?? "—"}</span>
      </DetailItem>
      <DetailItem label="区分">{formTypeLabel(member) || "—"}</DetailItem>
      <DetailItem label="Discord 名">{discordName(member) || "—"}</DetailItem>
      <DetailItem label="ユーザー名">{member.discord_username || "—"}</DetailItem>
      <DetailItem label="Discord ID">
        <span className="font-mono">{member.discord_id}</span>
      </DetailItem>
      <DetailItem label={member.join_status === "completed" ? "本入会日" : "仮入会日"}>
        <span className="font-mono">{formatDate(member.assigned_at ?? member.joined_at) || "—"}</span>
      </DetailItem>
      <DetailItem label="入会費">
        <PaymentBadge member={member} />
      </DetailItem>
      <DetailItem label="本入会">
        <JoinBadge status={member.join_status} />
      </DetailItem>
    </dl>
  )
}

/** 一覧の上に並べる人数。読み込めていないあいだは「—」を出す */
function StatItem({ label, value, caution = false }: { label: string; value: number | null; caution?: boolean }) {
  return (
    <div className="flex flex-col gap-1 bg-white px-5 py-4 sm:px-6 sm:py-5">
      <dt className="text-sm text-slate-600">{label}</dt>
      <dd className="flex items-baseline gap-1.5 text-sm text-slate-700">
        <span className={`text-3xl leading-snug font-bold ${caution ? "text-amber-800" : "text-heading"}`}>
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
  const [filters, setFilters] = useState<MemberFilters>(NO_FILTERS)
  const [page, setPage] = useState(1)
  const [selectedIds, setSelectedIds] = useState<ReadonlySet<string>>(new Set())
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

  const changeFilter = (changed: Partial<MemberFilters>) => {
    setFilters({ ...filters, ...changed })
    setPage(1)
    // 見えなくなった行が選択に残り、意図せず書き出されるのを防ぐ
    setSelectedIds(new Set())
  }

  // Register paid invitation
  const handleRegisterPaid = async (member: PreMember) => {
    setActionLoading(true)
    setError(null)
    await settlePayment({
      register: () => registerPaidInvitation(member.discord_id, noteInput),
      onSettled: (ok) => {
        setActionLoading(false)
        if (!ok) {
          setError(REGISTER_PAID_ERROR_MESSAGE)
          return
        }
        setSuccessMessage("入会費清算を完了しました")
        setTimeout(() => {
          setSelectedMember(null)
          setNoteInput("")
          setSuccessMessage(null)
        }, 1000)
      },
      // 検索・絞り込み・ページ番号は残す。失敗したときは、清算の成功とは別に一覧の取得エラーを出す
      reload: loadMembers,
    })
  }

  const registerFailed = error === REGISTER_PAID_ERROR_MESSAGE
  const preMembers = members.filter((member) => member.join_status === "not_applied")
  const paidCount = preMembers.filter((member) => member.is_paid).length
  // 検索と絞り込みは、読み込んだ一覧に対して画面の中だけで行う（API は変えない）
  const filtered = filterMembers(members, filters)
  const { rows, page: currentPage, pageCount, from, to } = paginate(filtered, page)

  const rowIds = rows.map((member) => member.discord_id)
  const selectedOnPage = rowIds.filter((id) => selectedIds.has(id)).length
  const allSelected = rowIds.length > 0 && selectedOnPage === rowIds.length

  const toggle = (ids: string[], checked: boolean) => {
    const next = new Set(selectedIds)
    for (const id of ids) {
      if (checked) next.add(id)
      else next.delete(id)
    }
    setSelectedIds(next)
  }

  const exportTargets = exportTargetsOf(filtered, selectedIds)
  const exportCsv = () => {
    const url = URL.createObjectURL(new Blob([toCsv(exportTargets)], { type: "text/csv;charset=utf-8" }))
    const link = document.createElement("a")
    link.href = url
    link.download = `members-${formatDate(new Date().toISOString())}.csv`
    link.click()
    URL.revokeObjectURL(url)
  }

  return (
    <>
      <div className="border-b border-amber-200 bg-amber-50 text-amber-800">
        <p className="mx-auto flex w-full max-w-6xl items-start gap-2 px-6 py-2.5 text-sm">
          <Lock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          個人情報を含む画面です。画面共有・スクリーンショットの扱いに注意してください。
        </p>
      </div>
      <main className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-6 pt-10 pb-18">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div className="flex flex-col gap-2">
            <h1 className="text-3xl leading-snug font-bold">会員管理・入会費照合</h1>
            <p className="text-sm leading-relaxed text-slate-700">
              {fiscalYear(new Date())}年度
              <span className="mx-2.5" aria-hidden="true">
                ·
              </span>
              仮入会者と今年度の入会者の一覧、入会費の支払い状況
            </p>
          </div>
          <div className="flex shrink-0 flex-col gap-3 sm:flex-row">
            <Link href="/members/year-end" className={btnSecondary}>
              進級・卒業の確認
            </Link>
            <button type="button" onClick={exportCsv} disabled={exportTargets.length === 0} className={btnSecondary}>
              CSV を書き出す
            </button>
          </div>
        </div>

        <PendingLeaves />

        {/* 1px のすき間から背景を見せて、区切り線にする */}
        <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-slate-200 bg-slate-200 lg:grid-cols-4">
          <StatItem label="仮入会" value={loaded ? preMembers.length : null} />
          <StatItem label="入会費 支払済み" value={loaded ? paidCount : null} />
          <StatItem label="本入会 完了（今年度）" value={loaded ? members.length - preMembers.length : null} />
          <StatItem label="入会費 未払い" value={loaded ? preMembers.length - paidCount : null} caution />
        </dl>

        {/* 清算のエラーは、モーダルを開いているあいだはモーダルの中に出す */}
        {error && !(selectedMember && registerFailed) && <ErrorAlert>{error}</ErrorAlert>}

        <section className="min-w-0 overflow-hidden rounded-lg border border-slate-200 bg-white" aria-label="仮入会者の一覧">
          <div className="flex flex-col gap-3 p-4 sm:px-5 lg:flex-row">
            <div className="flex min-w-0 flex-1 flex-col gap-1.5">
              <label htmlFor="member-search" className="text-xs font-semibold text-slate-700">
                検索
              </label>
              <input
                id="member-search"
                type="search"
                placeholder="Discord 名"
                value={filters.query}
                onChange={(e) => changeFilter({ query: e.target.value })}
                className={`${inputClass} h-11`}
              />
            </div>
            <div className="flex gap-3">
              <FilterSelect
                id="member-payment"
                label="入会費"
                value={filters.payment}
                options={[["all", "すべて"], ["unpaid", "未払い"], ["paid", "支払済み"]]}
                onChange={(payment) => changeFilter({ payment })}
              />
              <FilterSelect
                id="member-form-type"
                label="区分"
                value={filters.formType}
                options={[["all", "すべて"], ["aoyama-student", "在学生"], ["prospective-student", "入学見込み"], ["none", "不明"]]}
                onChange={(formType) => changeFilter({ formType })}
              />
              <FilterSelect
                id="member-join-status"
                label="本入会"
                value={filters.joinStatus}
                options={[["all", "すべて"], ["not_applied", "未申請"], ["completed", "完了"]]}
                onChange={(joinStatus) => changeFilter({ joinStatus })}
              />
            </div>
          </div>

          {/* 狭い画面では、学生番号・区分・仮入会日・本入会の列を省く（モーダルで確認できる） */}
          {rows.length > 0 ? (
            <table className="w-full border-t border-slate-200 text-left text-sm">
              <caption className="sr-only">仮入会者の一覧</caption>
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-700">
                <tr>
                  <th scope="col" className="w-12 sm:w-20">
                    <label className="flex h-11 items-center pl-4 sm:pl-5">
                      <input
                        type="checkbox"
                        aria-label="表示中の全員を選択"
                        checked={allSelected}
                        ref={(el) => {
                          if (el) el.indeterminate = selectedOnPage > 0 && !allSelected
                        }}
                        onChange={(e) => toggle(rowIds, e.target.checked)}
                        className={choiceClass}
                      />
                    </label>
                  </th>
                  <th scope="col" className="px-2 py-3.5 font-semibold sm:px-3">
                    氏名・Discord 名
                  </th>
                  <th scope="col" className="hidden px-3 py-3.5 font-semibold sm:table-cell">
                    学生番号
                  </th>
                  <th scope="col" className="hidden px-3 py-3.5 font-semibold lg:table-cell">
                    区分
                  </th>
                  <th scope="col" className="hidden px-3 py-3.5 font-semibold lg:table-cell">
                    仮入会日
                  </th>
                  <th scope="col" className="px-2 py-3.5 font-semibold sm:px-3">
                    入会費
                  </th>
                  <th scope="col" className="hidden px-3 py-3.5 font-semibold md:table-cell">
                    本入会
                  </th>
                  <th scope="col" className="py-3.5 pr-4 pl-2 text-right font-semibold sm:pr-5 sm:pl-3">
                    操作
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {rows.map((member) => {
                  const name = memberName(member) || "名前を取得できないメンバー"
                  const unpaid = paymentStatus(member) === "unpaid"
                  return (
                    <tr key={member.discord_id} className="h-14">
                      <td>
                        <label className="flex h-11 items-center pl-4 sm:pl-5">
                          <input
                            type="checkbox"
                            aria-label={`${name} を選択`}
                            checked={selectedIds.has(member.discord_id)}
                            onChange={(e) => toggle([member.discord_id], e.target.checked)}
                            className={choiceClass}
                          />
                        </label>
                      </td>
                      <td className="px-2 py-2 break-all sm:px-3">
                        <span className="block font-semibold text-slate-900">{memberName(member) || "—"}</span>
                        {/* 氏名が分からない人は、上の行が Discord 名になる */}
                        {member.name && <span className="block text-xs text-slate-600">{discordName(member) || "—"}</span>}
                      </td>
                      <td className="hidden px-3 py-2 font-mono whitespace-nowrap text-slate-700 sm:table-cell">
                        {member.student_number ?? "—"}
                      </td>
                      <td className="hidden px-3 py-2 whitespace-nowrap text-slate-700 lg:table-cell">{formTypeLabel(member) || "—"}</td>
                      <td className="hidden px-3 py-2 font-mono whitespace-nowrap text-slate-700 lg:table-cell">
                        {formatDate(member.assigned_at) || "—"}
                      </td>
                      <td className="px-2 py-2 whitespace-nowrap sm:px-3">
                        <PaymentBadge member={member} />
                      </td>
                      <td className="hidden px-3 py-2 whitespace-nowrap md:table-cell">
                        <JoinBadge status={member.join_status} />
                      </td>
                      <td className="py-2 pr-4 pl-2 text-right sm:pr-5 sm:pl-3">
                        <button
                          type="button"
                          onClick={() => {
                            if (registerFailed) setError(null)
                            setSelectedMember(member)
                          }}
                          aria-label={unpaid ? `${name} の支払いを記録` : `${name} の詳細`}
                          className={btnCompact}
                        >
                          {unpaid ? (
                            // 狭い画面では、名前の列の幅を確保するため短くする
                            <span>
                              <span className="hidden sm:inline">支払いを</span>記録
                            </span>
                          ) : (
                            "詳細"
                          )}
                        </button>
                      </td>
                    </tr>
                  )
                })}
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
                {filtered.length > 0 ? `${from}–${to} 件を表示（全 ${filtered.length} 件）` : "0 件"}
                {selectedIds.size > 0 && ` · ${exportTargets.length} 件を選択中`}
              </p>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setPage(currentPage - 1)}
                  disabled={currentPage <= 1}
                  className={btnCompact}
                >
                  前へ
                </button>
                <button
                  type="button"
                  onClick={() => setPage(currentPage + 1)}
                  disabled={currentPage >= pageCount}
                  className={btnCompact}
                >
                  次へ
                </button>
              </div>
            </div>
          )}
        </section>

        {/* Modal for member actions */}
        {selectedMember && paymentStatus(selectedMember) !== "unpaid" && (
          <ModalFrame labelledBy="detail-title" onBackdropClick={() => setSelectedMember(null)}>
            <div className="flex flex-col gap-5.5 overflow-y-auto p-6">
              <h2 id="detail-title" className={panelTitle}>
                会員の詳細
              </h2>
              <MemberDetail member={selectedMember} />
              <div className="flex justify-end">
                <button type="button" onClick={() => setSelectedMember(null)} className={btnSecondary}>
                  閉じる
                </button>
              </div>
            </div>
          </ModalFrame>
        )}
        {selectedMember && paymentStatus(selectedMember) === "unpaid" && (
          <ModalFrame labelledBy="settle-title">
            <div className="flex flex-col gap-5.5 overflow-y-auto p-6">
              <h2 id="settle-title" className={panelTitle}>
                入会費清算
              </h2>
              <MemberDetail member={selectedMember} />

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
