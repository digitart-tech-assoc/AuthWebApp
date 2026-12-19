// 役割: 刷新済み画面の共通ヘッダー（ui-design-policy.md 3 参照）

import { Suspense } from "react";
import Image from "next/image";
import Link from "next/link";
import { ArrowUpRight, Lock } from "lucide-react";
import { createSupabaseServer } from "@/lib/supabase";
import MemberBar, { MemberBarFallback, type MemberNavKey } from "./MemberBar";
import NavLink, { navLinkDefault } from "./NavLink";

export type SiteNavKey = "join" | "contact" | MemberNavKey;

const NAV_ITEMS: { key: SiteNavKey; href: string; label: string }[] = [
  { key: "join", href: "/join", label: "入会手続き" },
  { key: "contact", href: "/contact", label: "お問い合わせ" },
];

async function isSignedIn(): Promise<boolean> {
  try {
    const supabase = await createSupabaseServer();
    const {
      data: { user },
    } = await supabase.auth.getUser();
    return user !== null;
  } catch {
    // Supabase に接続できないときは未ログインとして表示する（ルート layout と同じ扱い）
    return false;
  }
}

type SiteHeaderProps = {
  /** 現在地として示すナビ項目 */
  current?: SiteNavKey;
};

export default async function SiteHeader({ current }: SiteHeaderProps) {
  const signedIn = await isSignedIn();

  return (
    <header className="border-t-2 border-signal bg-slate-900">
      {/* 狭い画面では、ロゴとログイン・ログアウトのボタンを 1 段目に、ナビを 2 段目に置く。
          ボタンだけが 1 段を占めて、ヘッダーが縦に長くならないようにするため */}
      <div className="mx-auto flex min-h-15 w-full max-w-6xl flex-wrap items-center justify-between gap-x-3 gap-y-1 px-6 py-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-1">
          <Link
            href="/join"
            className="flex items-center gap-2.5 text-base font-bold text-white focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-signal"
          >
            <Image src="/images/digitart_white_normal.svg" alt="" width={24} height={24} unoptimized />
            Digitart
            <span className="h-4.5 w-px bg-slate-700" aria-hidden="true" />
            <span className="font-mono text-sm font-medium text-slate-300">Account</span>
          </Link>
          {/* 公式サイトとは別の場所であることを示す、このサイトの正しいドメイン */}
          <p className="flex items-center gap-1.5 font-mono text-xs text-slate-300">
            <Lock className="size-3.5 shrink-0 text-signal" aria-hidden="true" />
            auth.digitart.jp
          </p>
        </div>
        <nav aria-label="メニュー" className="order-last -ml-2.5 flex w-full flex-wrap items-center sm:-ml-3 sm:gap-1 lg:order-none lg:ml-auto lg:w-auto">
          {NAV_ITEMS.map((item) => (
            <NavLink key={item.key} href={item.href} isCurrent={item.key === current}>
              {item.label}
            </NavLink>
          ))}
          <a href="https://www.digitart.jp" className={`${navLinkDefault} gap-1`}>
            公式サイト
            <ArrowUpRight className="size-4" aria-hidden="true" />
          </a>
        </nav>
        {/* `/` は将来整備する予定で、それまでの暫定として /join に遷移させている。整備時に見直す */}
        <a
          href={signedIn ? "/auth/signout?callbackUrl=%2Fjoin" : "/login"}
          className="inline-flex h-11 shrink-0 items-center rounded-md border border-slate-600 px-3.5 text-sm text-white transition-colors duration-150 hover:bg-slate-800 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-signal"
        >
          {signedIn ? "ログアウト" : "会員ログイン"}
        </a>
      </div>
      {signedIn && (
        // 権限は Backend に問い合わせるため、応答を待たずに画面のほかの部分を表示する
        <Suspense fallback={<MemberBarFallback />}>
          <MemberBar current={current} />
        </Suspense>
      )}
    </header>
  );
}
