// 役割: 刷新済み画面の共通フッター（ui-design-policy.md 参照）

import { ArrowUpRight } from "lucide-react";

export default function SiteFooter() {
  return (
    <footer className="border-t border-slate-200 bg-white">
      <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-3 px-6 py-6 text-sm text-slate-600">
        <p>
          © {new Date().getFullYear()} Digitart テクノロジー愛好会 · <span className="font-mono">auth.digitart.jp</span>
        </p>
        <a
          href="https://www.digitart.jp"
          className="inline-flex min-h-11 items-center gap-1 underline underline-offset-2 transition-colors duration-150 hover:text-slate-900 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-signal"
        >
          公式サイト www.digitart.jp
          <ArrowUpRight className="size-4" aria-hidden="true" />
        </a>
      </div>
    </footer>
  );
}
