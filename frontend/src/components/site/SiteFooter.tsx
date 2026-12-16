// 役割: 刷新済み画面の共通フッター（ui-design-policy.md 参照）

import Link from "next/link";
import { textLink } from "./siteStyles";

export default function SiteFooter() {
  return (
    <footer className="border-t border-slate-200 bg-white">
      <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-6 text-sm text-slate-600">
        <p>© {new Date().getFullYear()} Digitart テクノロジー愛好会</p>
        <nav aria-label="フッターナビゲーション" className="flex flex-wrap items-center gap-5">
          <Link href="/privacy" className={`${textLink} text-slate-700`}>
            プライバシーポリシー
          </Link>
        </nav>
      </div>
    </footer>
  );
}
