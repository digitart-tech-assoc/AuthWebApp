// 役割: 刷新済み画面の共通ヘッダー（ui-design-policy.md 3 参照）

import Image from "next/image";
import Link from "next/link";
import { ArrowUpRight, Lock } from "lucide-react";
import { createSupabaseServer } from "@/lib/supabase";

export type SiteNavKey = "join" | "contact";

const NAV_ITEMS: { key: SiteNavKey; href: string; label: string }[] = [
  { key: "join", href: "/join", label: "入会手続き" },
  { key: "contact", href: "/contact", label: "お問い合わせ" },
];

const navLinkClass =
  "inline-flex min-h-11 items-center border-b-2 px-3 text-sm transition-colors duration-150 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-signal";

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
      <div className="mx-auto flex min-h-15 w-full max-w-6xl flex-wrap items-center justify-between gap-3 px-6 py-2">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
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
        <nav aria-label="メニュー" className="flex flex-wrap items-center gap-1">
          {NAV_ITEMS.map((item) =>
            item.key === current ? (
              <Link
                key={item.key}
                href={item.href}
                aria-current="page"
                className={`${navLinkClass} border-signal font-semibold text-white`}
              >
                {item.label}
              </Link>
            ) : (
              <Link key={item.key} href={item.href} className={`${navLinkClass} border-transparent text-slate-300 hover:text-white`}>
                {item.label}
              </Link>
            ),
          )}
          <a href="https://www.digitart.jp" className={`${navLinkClass} gap-1 border-transparent text-slate-300 hover:text-white`}>
            公式サイト
            <ArrowUpRight className="size-4" aria-hidden="true" />
          </a>
          {/* `/` は将来整備する予定で、それまでの暫定として /join に遷移させている。整備時に見直す */}
          <a
            href={signedIn ? "/auth/signout?callbackUrl=%2Fjoin" : "/login"}
            className="ml-2 inline-flex h-11 items-center rounded-md border border-slate-600 px-3.5 text-sm text-white transition-colors duration-150 hover:bg-slate-800 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-signal"
          >
            {signedIn ? "ログアウト" : "会員ログイン"}
          </a>
        </nav>
      </div>
    </header>
  );
}
