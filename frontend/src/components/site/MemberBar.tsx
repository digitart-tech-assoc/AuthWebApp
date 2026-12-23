// 役割: ヘッダーの 2 段目。ログイン中の会員向けのナビと、自分の権限の表示（ui-design-policy.md 原則 3）

import { getSessionRole } from "@/lib/backendAuth";
import { canEditStudentProfile, hasMemberPrivilege, isAdmin, roleLabel } from "@/lib/permissions";
import NavLink from "./NavLink";

export type MemberNavKey = "roles" | "members" | "profile";

/** 権限を問い合わせているあいだの枠。表示後に本文がずれないよう、高さをそろえる */
export function MemberBarFallback() {
  return <div className="min-h-13 border-t border-slate-700" aria-hidden="true" />;
}

async function fetchRole(): Promise<string | null> {
  try {
    return await getSessionRole();
  } catch {
    // 権限を取得できなくても、ほかの部分は表示する
    return null;
  }
}

type MemberBarProps = {
  /** 現在地として示すナビ項目 */
  current?: string;
};

export default async function MemberBar({ current }: MemberBarProps) {
  const role = await fetchRole();
  const label = roleLabel(role);
  if (!label) return null;

  const admin = isAdmin(role);
  // 表示の出し分けだけを行う。画面を開けるかどうかは、各画面と Backend が判定する
  const items: { key: MemberNavKey; href: string; label: string; visible: boolean }[] = [
    { key: "roles", href: "/roles", label: admin ? "ロール管理" : "マイロール", visible: hasMemberPrivilege(role) },
    { key: "members", href: "/members", label: "会員管理", visible: admin },
    { key: "profile", href: "/profile", label: "プロフィール", visible: canEditStudentProfile(role) },
  ];
  const visibleItems = items.filter((item) => item.visible);

  return (
    <div className="border-t border-slate-700">
      <div className="mx-auto flex min-h-13 w-full max-w-6xl flex-wrap items-center justify-between gap-x-3 px-6 py-1">
        {visibleItems.length > 0 && (
          <nav aria-label="会員メニュー" className="-ml-2.5 flex flex-wrap items-center sm:-ml-3 sm:gap-1">
            {visibleItems.map((item) => (
              <NavLink key={item.key} href={item.href} isCurrent={item.key === current}>
                {item.label}
              </NavLink>
            ))}
          </nav>
        )}
        <p className="ml-auto flex items-center gap-2 py-1.5 text-xs text-slate-300">
          権限
          <span className="rounded-sm border border-slate-600 px-1.5 py-0.5 font-semibold text-white">{label}</span>
        </p>
      </div>
    </div>
  );
}
