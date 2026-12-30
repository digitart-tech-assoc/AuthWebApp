// 役割: 会員管理の一覧の絞り込み・ページ送り・CSV の書き出し

import type { PreMember } from "@/actions/members";

export type MemberFilters = {
  payment: "all" | "paid" | "unpaid";
  /** 申請の区分（form_type）。none は、申請と結び付いていない人 */
  formType: "all" | "aoyama-student" | "prospective-student" | "none";
  joinStatus: "all" | PreMember["join_status"];
};

export const NO_FILTERS: MemberFilters = { payment: "all", formType: "all", joinStatus: "all" };

export const FORM_TYPE_LABELS: Record<string, string> = {
  "aoyama-student": "在学生",
  "prospective-student": "入学見込み",
};
export const JOIN_STATUS_LABELS = { not_applied: "未申請", completed: "完了" } as const;

export const PAGE_SIZE = 20;

/** Discord 名。サーバーでの表示名を優先し、なければユーザー名にする（取得できないときは空文字） */
export function discordName(member: PreMember): string {
  return member.discord_display_name || member.discord_username || "";
}

/** 一覧の見出しに出す名前。氏名を優先し、氏名が分からない人は Discord 名にする */
export function memberName(member: PreMember): string {
  return member.name || discordName(member);
}

/** 入会費の状態。本入会を終えた人は、支払いの記録の有無によらず対象外（null）とする（#422） */
export function paymentStatus(member: PreMember): "paid" | "unpaid" | null {
  if (member.join_status === "completed") return null;
  return member.is_paid ? "paid" : "unpaid";
}

export const PAYMENT_LABELS = { paid: "支払済み", unpaid: "未払い" } as const;

/** 申請の区分。申請と結び付いていない人は空文字 */
export function formTypeLabel(member: PreMember): string {
  return member.form_type ? (FORM_TYPE_LABELS[member.form_type] ?? "その他") : "";
}

/** 全角と半角、大文字と小文字、空白の有無の違いをなくす */
const normalize = (value: string) => value.normalize("NFKC").toLowerCase().replace(/\s+/g, "");

/** 学生番号・氏名・Discord の表示名とユーザー名の部分一致で探す。未払いの人を先に出す */
export function searchMembers(members: PreMember[], query: string): PreMember[] {
  const keyword = normalize(query);
  if (!keyword) return [];
  return members
    .filter((member) =>
      [member.student_number, member.name, member.discord_display_name, member.discord_username].some((value) =>
        normalize(value ?? "").includes(keyword),
      ),
    )
    .sort((a, b) => Number(paymentStatus(b) === "unpaid") - Number(paymentStatus(a) === "unpaid"));
}

/** 入会費・区分・本入会の状態で絞り込む */
export function filterMembers(members: PreMember[], { payment, formType, joinStatus }: MemberFilters): PreMember[] {
  return members.filter((member) => {
    if (payment !== "all" && paymentStatus(member) !== payment) return false;
    if (formType !== "all" && (member.form_type ?? "none") !== formType) return false;
    if (joinStatus !== "all" && member.join_status !== joinStatus) return false;
    return true;
  });
}

/** 仮入会日（本入会を終えた人は本入会日）の新しい順に並べる。どちらもない人は最後にする */
export function sortByNewest(members: PreMember[]): PreMember[] {
  const time = (member: PreMember) => Date.parse(member.assigned_at ?? member.joined_at ?? "") || 0;
  return [...members].sort((a, b) => time(b) - time(a));
}

/** page は 1 始まり。範囲外のページは、いちばん近いページに直す */
export function paginate<T>(items: T[], page: number, size = PAGE_SIZE) {
  const pageCount = Math.max(1, Math.ceil(items.length / size));
  const current = Math.min(Math.max(1, page), pageCount);
  const start = (current - 1) * size;
  const rows = items.slice(start, start + size);
  return { rows, page: current, pageCount, from: rows.length > 0 ? start + 1 : 0, to: start + rows.length };
}

const inTokyo = (options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Tokyo", ...options });

/** 日本時間の日付（YYYY-MM-DD）。日付がないときは空文字 */
export function formatDate(iso: string | null): string {
  return iso ? inTokyo({ year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(iso)) : "";
}

/** 日本時間の日時（YYYY-MM-DD HH:mm） */
export function formatDateTime(iso: string): string {
  return inTokyo({ year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
}

/** 4 月始まりの年度（日本時間） */
export function fiscalYear(date: Date): number {
  const [year, month] = formatDate(date.toISOString()).split("-").map(Number);
  return month >= 4 ? year : year - 1;
}

/** 表計算ソフトで数式として実行されないよう、先頭が記号の値には ' を付ける */
function csvCell(value: string): string {
  const safe = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value;
  return `"${safe.replaceAll('"', '""')}"`;
}

/** 一覧に出している項目の CSV。Excel で文字化けしないよう BOM を付ける */
export function toCsv(members: PreMember[]): string {
  const lines = members.map((member) => {
    const payment = paymentStatus(member);
    return [
      member.name ?? "",
      member.student_number ?? "",
      formTypeLabel(member),
      discordName(member),
      formatDate(member.assigned_at),
      payment ? PAYMENT_LABELS[payment] : "—",
      JOIN_STATUS_LABELS[member.join_status],
    ];
  });
  return "\uFEFF" + [["氏名", "学生番号", "区分", "Discord 名", "仮入会日", "入会費", "本入会"], ...lines].map((line) => line.map(csvCell).join(",")).join("\r\n") + "\r\n";
}

/**
 * CSV に書き出す人。選択した人を対象にし、何も選択していないときだけ絞り込んだ一覧の全員にする。
 * 選択した人が清算などで絞り込みから外れたときは 0 件とし、意図しない全員の書き出しを防ぐ
 */
export function exportTargetsOf(filtered: PreMember[], selectedIds: ReadonlySet<string>): PreMember[] {
  if (selectedIds.size === 0) return filtered;
  return filtered.filter((member) => selectedIds.has(member.discord_id));
}
