// 役割: 刷新済み画面の共通の枠（ヘッダー・フッター・書体。ui-design-policy.md 参照）

import { Noto_Sans_JP } from "next/font/google";
import SiteHeader, { type SiteNavKey } from "./SiteHeader";
import SiteFooter from "./SiteFooter";

const notoSansJp = Noto_Sans_JP({
  variable: "--font-noto-sans-jp",
  subsets: ["latin"],
  // 日本語の字形はサブセットの指定がないため、先読みせずに必要な分だけ読み込む
  preload: false,
});

type SiteShellProps = {
  /** 現在地として示すナビ項目 */
  current?: SiteNavKey;
  children: React.ReactNode;
};

export default function SiteShell({ current, children }: SiteShellProps) {
  return (
    <div className={`${notoSansJp.variable} flex flex-1 flex-col bg-background font-site text-heading`}>
      <SiteHeader current={current} />
      <div className="flex-1">{children}</div>
      <SiteFooter />
    </div>
  );
}
