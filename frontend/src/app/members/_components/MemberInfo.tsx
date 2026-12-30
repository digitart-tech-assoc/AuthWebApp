// 役割: 会員管理の画面で共通に使う、状態のバッジと会員の情報の一覧

import type { PreMember } from "@/actions/members"
import { discordName, formatDate, formTypeLabel, JOIN_STATUS_LABELS, PAYMENT_LABELS, paymentStatus } from "./memberList"

const badgeBase = "inline-flex items-center rounded-sm border px-2 py-0.5 text-xs font-semibold"
const badgeNeutral = `${badgeBase} border-slate-300 bg-white text-slate-700`
const badgeVerified = `${badgeBase} border-signal-line bg-signal-subtle text-lime-800`

export function PaymentBadge({ member }: { member: PreMember }) {
  const status = paymentStatus(member)
  if (!status) return "—"
  return <span className={status === "paid" ? badgeVerified : badgeNeutral}>{PAYMENT_LABELS[status]}</span>
}

export function JoinBadge({ status }: { status: PreMember["join_status"] }) {
  return <span className={status === "completed" ? badgeVerified : badgeNeutral}>{JOIN_STATUS_LABELS[status]}</span>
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
export function MemberDetail({ member }: { member: PreMember }) {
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
