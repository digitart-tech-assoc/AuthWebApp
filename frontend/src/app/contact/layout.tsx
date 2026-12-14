// 役割: /contact のレイアウト（刷新済みのヘッダー・フッターと書体）

import { Noto_Sans_JP } from "next/font/google";
import SiteHeader from "@/components/site/SiteHeader";
import SiteFooter from "@/components/site/SiteFooter";

const notoSansJp = Noto_Sans_JP({
  variable: "--font-noto-sans-jp",
  subsets: ["latin"],
  // 日本語の字形はサブセットの指定がないため、先読みせずに必要な分だけ読み込む
  preload: false,
});

export default function ContactLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <div className={`${notoSansJp.variable} flex flex-1 flex-col bg-background font-site text-heading`}>
      <SiteHeader current="contact" />
      <div className="flex-1">{children}</div>
      <SiteFooter />
    </div>
  );
}
