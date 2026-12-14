import { Noto_Sans_JP } from "next/font/google";
import { SiteFooter } from "./_components/SiteFooter";
import { SiteHeader } from "./_components/SiteHeader";

/**
 * 公式サイトと同じ和文フォント。欧文はルートレイアウトの Geist を使う（globals.css の --font-site）。
 * 日本語は next/font の subsets にないため先読みはせず、使う文字の分だけ読み込まれる
 */
const notoSansJp = Noto_Sans_JP({
  variable: "--font-noto-sans-jp",
  preload: false,
  display: "swap",
});

/**
 * 公式サイト（digitart.jp）の「Contact」から遷移してくるため、公式サイトの 1 ページに見えるレイアウトにする。
 * 認証システム共通のヘッダー（ログインボタンを含む）は、ルートレイアウト側でこの画面のみ非表示にしている。
 */
export default function ContactLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <div
      className={`${notoSansJp.variable} flex flex-1 flex-col bg-white font-site text-slate-900 selection:bg-brand-100`}
    >
      <SiteHeader />
      <main>{children}</main>
      <div className="flex flex-1 flex-col justify-end bg-slate-900">
        <SiteFooter />
      </div>
    </div>
  );
}
