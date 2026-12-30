// 役割: 確認を始めた後に会員になり、対象に入っていない人の一覧

import type { UntargetedMember } from "@/actions/yearEnd"
import { panelTitle } from "@/components/site/siteStyles"
import { formatDate } from "../../_components/memberList"
import { gradeLabel } from "./yearEndList"

export default function UntargetedMembers({ members }: { members: UntargetedMember[] }) {
  if (members.length === 0) return null
  return (
    <section className="min-w-0 overflow-hidden rounded-lg border border-amber-200 bg-white" aria-labelledby="untargeted-title">
      <div className="flex flex-col gap-1.5 bg-amber-50 p-4 text-sm text-amber-800 sm:px-5">
        <h2 id="untargeted-title" className={panelTitle}>
          対象に入っていない会員（{members.length} 名）
        </h2>
        <p>
          確認を始めた後に会員になった人です。学年は自動では変わりません。進級する人には、4 月にプロフィールの学年を選び直してもらってください。
        </p>
      </div>
      {/* 狭い画面では、学生番号の列を省く */}
      <table className="w-full border-t border-amber-200 text-left text-sm">
        <caption className="sr-only">対象に入っていない会員の一覧</caption>
        <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-700">
          <tr>
            <th scope="col" className="px-4 py-3.5 font-semibold sm:px-5">
              氏名・Discord 名
            </th>
            <th scope="col" className="hidden px-3 py-3.5 font-semibold md:table-cell">
              学生番号
            </th>
            <th scope="col" className="px-3 py-3.5 font-semibold">
              学年
            </th>
            <th scope="col" className="px-3 py-3.5 pr-5 font-semibold">
              会員になった日
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-200">
          {members.map((member) => (
            <tr key={member.discord_id} className="h-14 text-slate-700">
              <td className="px-4 py-2 break-all sm:px-5">
                <span className="block font-semibold text-slate-900">
                  {member.name ?? member.discord_name ?? "名前を取得できないメンバー"}
                </span>
                {member.name && <span className="block text-xs text-slate-600">{member.discord_name ?? "—"}</span>}
              </td>
              <td className="hidden px-3 py-2 font-mono whitespace-nowrap md:table-cell">{member.student_number ?? "—"}</td>
              <td className="px-3 py-2 whitespace-nowrap">{gradeLabel(member) || "—"}</td>
              <td className="px-3 py-2 pr-5 font-mono whitespace-nowrap">{formatDate(member.member_since) || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}
