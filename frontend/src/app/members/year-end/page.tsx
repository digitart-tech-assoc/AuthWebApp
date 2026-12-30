"use client"

// 役割: 進級・卒業の確認 (/members/year-end)。対象者と回答の一覧、確認の開始

import { useCallback, useEffect, useState } from "react"
import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { CircleAlert, Lock } from "lucide-react"
import { getYearEndOverview, type YearEndOverview } from "@/actions/yearEnd"
import { inputClass } from "@/components/forms/FormField"
import { alertError, alertNeutral, textLink } from "@/components/site/siteStyles"
import { ANSWER_LABELS, answerLabel } from "@/lib/yearEndAnswer"
import { formatDate } from "../_components/memberList"
import ApplyPanel from "./_components/ApplyPanel"
import PostRetry from "./_components/PostRetry"
import StartPanel from "./_components/StartPanel"
import UntargetedMembers from "./_components/UntargetedMembers"
import { actionLabel, countYearEnd, filterYearEnd, gradeLabel, KIND_LABELS, membershipLabel, type YearEndFilters } from "./_components/yearEndList"

const selectClass = `${inputClass} h-11 cursor-pointer`

function FilterField({ id, label, children }: { id: string; label: string; children: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-1 flex-col gap-1.5 sm:w-44 sm:flex-none">
      <label htmlFor={id} className="text-xs font-semibold text-slate-700">
        {label}
      </label>
      {children}
    </div>
  )
}

export default function YearEndPage() {
  // 会員管理のお知らせから、届け出のある年度を開くために使う
  const initialYear = Number(useSearchParams().get("fiscal_year")) || undefined
  const [overview, setOverview] = useState<YearEndOverview | null>(null)
  const [failed, setFailed] = useState(false)
  const [filters, setFilters] = useState<YearEndFilters>({ kind: "all", answer: initialYear ? "leave" : "all" })

  const load = useCallback(
    (fiscalYear?: number) =>
      getYearEndOverview(fiscalYear)
        .catch(() => null)
        .then((result) => {
          setFailed(result === null)
          if (result) setOverview(result)
        }),
    [],
  )

  useEffect(() => {
    load(initialYear)
  }, [load, initialYear])

  const rows = overview ? filterYearEnd(overview.members, filters) : []
  const counts = overview ? countYearEnd(overview.members) : null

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
          <h1 className="text-3xl leading-snug font-bold">進級・卒業の確認</h1>
          <p className="text-sm">
            <Link href="/members" className={textLink}>
              会員管理に戻る
            </Link>
          </p>
        </div>

        {failed && (
          <div role="alert" className={alertError}>
            <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            一覧を取得できませんでした。時間をおいて再度お試しください。
          </div>
        )}

        {overview?.can_start && <StartPanel fiscalYear={overview.fiscal_year} onStarted={() => load(overview.fiscal_year)} />}
        {overview && !overview.can_start && (
          <p className={alertNeutral}>
            {overview.round
              ? `${formatDate(overview.round.started_at)} に始めました。締め切りは ${overview.round.closes_on} です（${overview.round.is_open ? "受付中" : "受付終了"}）。`
              : `${overview.fiscal_year}年度の確認は始めていません。始められるのは、年度末の 2 月と 3 月です。`}
          </p>
        )}

        {overview?.round?.is_open && !overview.round.posted && <PostRetry onPosted={() => load(overview.fiscal_year)} />}

        {overview?.round && !overview.round.is_open && (
          <ApplyPanel key={overview.fiscal_year} overview={overview} onApplied={() => load(overview.fiscal_year)} />
        )}

        <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-slate-200 bg-slate-200 lg:grid-cols-4">
          {(
            [
              ["卒業の対象", counts?.graduating],
              ["うち未回答", counts?.unanswered],
              ["ほかの人の届け出", counts?.notified],
              ["要確認", counts?.review],
            ] as const
          ).map(([label, value]) => (
            <div key={label} className="flex flex-col gap-1 bg-white px-5 py-4 sm:px-6 sm:py-5">
              <dt className="text-sm text-slate-600">{label}</dt>
              <dd className="flex items-baseline gap-1.5 text-sm text-slate-700">
                <span className="text-3xl leading-snug font-bold text-heading">{value ?? "—"}</span>名
              </dd>
            </div>
          ))}
        </dl>

        {overview && <UntargetedMembers members={overview.untargeted} />}

        <section className="min-w-0 overflow-hidden rounded-lg border border-slate-200 bg-white" aria-label="対象者と回答の一覧">
          <div className="flex flex-wrap gap-3 p-4 sm:px-5">
            <FilterField id="year-end-year" label="年度">
              <select
                id="year-end-year"
                className={selectClass}
                value={overview?.fiscal_year ?? ""}
                disabled={!overview}
                onChange={(e) => load(Number(e.target.value))}
              >
                {overview?.years.map((year) => (
                  <option key={year} value={year}>
                    {year}年度
                  </option>
                ))}
              </select>
            </FilterField>
            <FilterField id="year-end-kind" label="区分">
              <select
                id="year-end-kind"
                className={selectClass}
                value={filters.kind}
                onChange={(e) => setFilters({ ...filters, kind: e.target.value as YearEndFilters["kind"] })}
              >
                <option value="all">すべて</option>
                {Object.entries(KIND_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </FilterField>
            <FilterField id="year-end-answer" label="回答">
              <select
                id="year-end-answer"
                className={selectClass}
                value={filters.answer}
                onChange={(e) => setFilters({ ...filters, answer: e.target.value as YearEndFilters["answer"] })}
              >
                <option value="all">すべて</option>
                <option value="none">未回答・届け出なし</option>
                <option value="needs_number">進学・新しい学生番号が未登録</option>
                {Object.entries(ANSWER_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </FilterField>
          </div>

          {rows.length > 0 ? (
            // 狭い画面では、学生番号・学年・区分・回答日・会員種別の列を省く
            <table className="w-full border-t border-slate-200 text-left text-sm">
              <caption className="sr-only">対象者と回答の一覧</caption>
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-700">
                <tr>
                  <th scope="col" className="px-4 py-3.5 font-semibold sm:px-5">
                    氏名・Discord 名
                  </th>
                  <th scope="col" className="hidden px-3 py-3.5 font-semibold md:table-cell">
                    学生番号
                  </th>
                  <th scope="col" className="hidden px-3 py-3.5 font-semibold sm:table-cell">
                    学年
                  </th>
                  <th scope="col" className="hidden px-3 py-3.5 font-semibold sm:table-cell">
                    区分
                  </th>
                  <th scope="col" className="px-3 py-3.5 font-semibold">
                    回答
                  </th>
                  <th scope="col" className="hidden px-3 py-3.5 font-semibold lg:table-cell">
                    回答日
                  </th>
                  <th scope="col" className="px-3 py-3.5 font-semibold">
                    反映
                  </th>
                  <th scope="col" className="hidden px-3 py-3.5 pr-5 font-semibold lg:table-cell">
                    今の会員種別
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {rows.map((member) => (
                  <tr key={member.discord_id} className="h-14 text-slate-700">
                    <td className="px-4 py-2 break-all sm:px-5">
                      <span className="block font-semibold text-slate-900">
                        {member.name ?? member.discord_name ?? "名前を取得できないメンバー"}
                      </span>
                      {member.name && <span className="block text-xs text-slate-600">{member.discord_name ?? "—"}</span>}
                    </td>
                    <td className="hidden px-3 py-2 font-mono whitespace-nowrap md:table-cell">{member.student_number ?? "—"}</td>
                    <td className="hidden px-3 py-2 whitespace-nowrap sm:table-cell">{gradeLabel(member) || "—"}</td>
                    <td className="hidden px-3 py-2 whitespace-nowrap sm:table-cell">{member.kind ? KIND_LABELS[member.kind] : "—"}</td>
                    <td className={`px-3 py-2 ${member.answer ? "text-slate-900" : ""}`}>
                      {answerLabel(member)}
                      {member.needs_new_student_number && (
                        <span className="block text-xs text-amber-800">新しい学生番号が未登録</span>
                      )}
                    </td>
                    <td className="hidden px-3 py-2 font-mono whitespace-nowrap lg:table-cell">{formatDate(member.answered_at) || "—"}</td>
                    <td className="px-3 py-2">{actionLabel(member)}</td>
                    <td className="hidden px-3 py-2 pr-5 whitespace-nowrap lg:table-cell">{membershipLabel(member)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="border-t border-slate-200 px-6 py-10 text-center text-sm text-slate-600">
              {!overview
                ? failed
                  ? "一覧を表示できません"
                  : "読み込み中..."
                : overview.members.length > 0
                  ? "条件に合う人がいません"
                  : "対象者も届け出もありません"}
            </p>
          )}
          {overview && (
            <p className="border-t border-slate-200 px-4 py-3 text-sm text-slate-600 sm:px-5" role="status">
              {rows.length} 件
            </p>
          )}
        </section>
      </main>
    </>
  )
}
