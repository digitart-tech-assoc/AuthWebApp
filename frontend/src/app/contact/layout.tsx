import type { Metadata } from "next";
import ContactFooter from "./_components/ContactFooter";
import ContactHeader from "./_components/ContactHeader";

export const metadata: Metadata = {
  title: "お問い合わせ｜Digitart テクノロジー愛好会",
  description: "Digitart テクノロジー愛好会へのお問い合わせフォームです。",
};

/**
 * 公式サイト（digitart.jp）の「Contact」から遷移してくるため、ヘッダー・フッターを公式サイトにそろえる。
 * 認証システム共通のヘッダー（ログインボタンを含む）は、ルートレイアウト側でこの画面のみ非表示にしている。
 */
export default function ContactLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <div className="flex flex-1 flex-col font-sans">
      <ContactHeader />
      {children}
      <ContactFooter />
    </div>
  );
}
