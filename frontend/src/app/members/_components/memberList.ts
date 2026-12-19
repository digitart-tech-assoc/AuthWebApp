// 役割: メンバー管理の一覧の絞り込みとページ送り

import type { PreMember } from "@/actions/members";

export type PaymentFilter = "all" | "paid" | "unpaid";

export const PAGE_SIZE = 20;

/** Discord のユーザー名・表示名・ID の部分一致（大文字と小文字は区別しない）と、入会費の状態で絞り込む */
export function filterMembers(members: PreMember[], query: string, payment: PaymentFilter): PreMember[] {
  const keyword = query.trim().toLowerCase();
  return members.filter((member) => {
    if (payment !== "all" && member.is_paid !== (payment === "paid")) return false;
    return [member.discord_username, member.discord_display_name, member.discord_id].some((value) =>
      (value ?? "").toLowerCase().includes(keyword),
    );
  });
}

/** 登録日の新しい順に並べる。登録日がない人は最後にする */
export function sortByNewest(members: PreMember[]): PreMember[] {
  const time = (member: PreMember) => (member.assigned_at ? Date.parse(member.assigned_at) : 0);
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
