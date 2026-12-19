"use client"

// 役割: メンバー管理 (/members)。仮入会者の一覧と入会費の清算

import { useState, useCallback, useEffect } from "react"
import { CircleAlert, CircleCheck } from "lucide-react"
import {
  getPreMemberList,
  registerPaidInvitation,
  PreMember,
} from "@/actions/members"
import FormField, { inputClass } from "@/components/forms/FormField"
import ModalFrame from "@/components/site/ModalFrame"
import { alertError, alertVerified, btnPrimary, btnSecondary, formActions, panelTitle } from "@/components/site/siteStyles"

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
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState("")
  const [selectedMember, setSelectedMember] = useState<PreMember | null>(null)
  const [noteInput, setNoteInput] = useState("")
  const [actionLoading, setActionLoading] = useState(false)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)

  // Fetch pre-member list
  const loadMembers = useCallback(async (query?: string) => {
    setLoading(true)
    setError(null)
    try {
      const result = await getPreMemberList(query || undefined)
      setMembers(result)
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

  // Handle search
  const handleSearch = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    loadMembers(searchQuery)
  }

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
  const unpaidCount = members.filter((member) => !member.is_paid).length

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
      <div className="flex flex-col gap-2.5">
        <h1 className="text-3xl leading-snug font-bold">メンバー管理</h1>
        <p className="text-body text-slate-700">仮入会者の確認と、入会費の清算を行います。</p>
      </div>

      {/* Search */}
      <form onSubmit={handleSearch} className="flex flex-col gap-3 sm:flex-row">
        <input
          type="text"
          aria-label="Discord ID で検索"
          placeholder="Discord ID で検索"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          className={`${inputClass} h-11 min-w-0 sm:flex-1`}
        />
        <div className="flex gap-3">
          <button type="submit" disabled={loading} className={`${btnPrimary} flex-1 whitespace-nowrap sm:flex-none`}>
            {loading ? "検索中..." : "検索"}
          </button>
          <button
            type="button"
            onClick={() => {
              setSearchQuery("")
              loadMembers()
            }}
            className={`${btnSecondary} flex-1 whitespace-nowrap sm:flex-none`}
          >
            クリア
          </button>
        </div>
      </form>

      {/* 清算のエラーは、モーダルを開いているあいだはモーダルの中に出す */}
      {error && !(selectedMember && registerFailed) && <ErrorAlert>{error}</ErrorAlert>}

      {/* 一覧性を優先し、管理者が判断に使う項目（名前・Discord ID・登録日・支払い状態）だけを表に出す。
          Supabase ID と User ID は見ても判断に使えないため表示しない。
          狭い画面では Discord ID と登録日の列を省く（Discord ID は清算のモーダルで確かめられる） */}
      {members.length > 0 ? (
        <div className="flex min-w-0 flex-col gap-3">
          <p className="text-sm text-slate-600" aria-live="polite">
            {members.length} 人（未払い {unpaidCount} 人）
          </p>
          <div className="min-w-0 overflow-hidden rounded-lg border border-slate-200 bg-white">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">仮入会者の一覧</caption>
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
                <tr>
                  <th scope="col" className="py-3 pr-3 pl-4 font-semibold sm:pl-6">
                    メンバー
                  </th>
                  <th scope="col" className="hidden px-3 py-3 font-semibold md:table-cell">
                    Discord ID
                  </th>
                  <th scope="col" className="hidden px-3 py-3 font-semibold sm:table-cell">
                    登録日
                  </th>
                  <th scope="col" className="px-3 py-3 font-semibold">
                    入会費
                  </th>
                  <th scope="col" className="py-3 pr-4 pl-3 sm:pr-6">
                    <span className="sr-only">操作</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {members.map((member) => (
                  <tr key={member.discord_id}>
                    <td className="py-3.5 pr-3 pl-4 align-middle sm:pl-6">
                      <p className="font-bold break-all text-slate-900">{member.discord_username || "—"}</p>
                      {member.discord_display_name && member.discord_display_name !== member.discord_username && (
                        <p className="text-xs break-all text-slate-600">{member.discord_display_name}</p>
                      )}
                    </td>
                    <td className="hidden px-3 py-3.5 align-middle font-mono text-xs text-slate-700 md:table-cell">
                      {member.discord_id}
                    </td>
                    <td className="hidden px-3 py-3.5 align-middle whitespace-nowrap text-slate-700 sm:table-cell">
                      {member.assigned_at ? (
                        <time dateTime={member.assigned_at} title={new Date(member.assigned_at).toLocaleString("ja-JP")}>
                          {new Date(member.assigned_at).toLocaleDateString("ja-JP")}
                        </time>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="px-3 py-3.5 align-middle whitespace-nowrap">
                      <PaymentBadge isPaid={member.is_paid} />
                    </td>
                    <td className="py-3.5 pr-4 pl-3 text-right align-middle sm:pr-6">
                      {!member.is_paid && (
                        <button
                          type="button"
                          onClick={() => {
                            if (registerFailed) setError(null)
                            setSelectedMember(member)
                          }}
                          className={`${btnSecondary} whitespace-nowrap`}
                        >
                          詳細
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <p className="rounded-lg border border-slate-200 bg-white px-6 py-10 text-center text-sm text-slate-600">
          {loading ? "読み込み中..." : "Pre-member がいません"}
        </p>
      )}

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
  )
}
