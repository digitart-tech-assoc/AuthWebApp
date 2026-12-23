// 役割: 会員・仮会員の権限を確認できなかった方への案内 (/non-member)

import type { Metadata } from "next";
import Link from "next/link";
import { btnPrimary, btnSecondary, panel, panelTitle } from "@/components/site/siteStyles";

export const metadata: Metadata = {
  title: "Digitart テクノロジー愛好会へようこそ | Digitart サークル認証システム",
};

export default function NonMemberPage() {
  return (
    <main className="mx-auto w-full max-w-6xl px-6 pt-12 pb-18">
      <div className="mx-auto flex max-w-4xl flex-col gap-8">
        <div className="flex flex-col gap-2">
          <h1 className="text-3xl leading-snug font-bold">Digitart テクノロジー愛好会へようこそ</h1>
          <p className="text-body text-slate-700">青山学院大学の学生による、学びと交流のコミュニティ</p>
        </div>

        <div className="grid gap-6 md:grid-cols-5">
          <section className={`${panel} flex flex-col gap-6 md:col-span-3`}>
            <p className="text-body text-slate-700">
              テクノロジーに興味がある学生が集い、ワークショップやハッカソン、勉強会を開催しています。興味のある方は仮入会から参加してください。
            </p>
            <div className="mt-auto flex flex-col gap-3 sm:flex-row">
              <Link href="/join/form" className={btnPrimary}>
                入会フォームへ
              </Link>
              <Link href="/contact" className={btnSecondary}>
                お問い合わせ
              </Link>
            </div>
          </section>

          <section className={`${panel} flex flex-col gap-6 md:col-span-2`} aria-labelledby="member-benefits">
            <div className="flex flex-col gap-2">
              <p className="flex items-center gap-2.5 text-sm text-slate-700">
                <span className="size-2 shrink-0 bg-signal" aria-hidden="true" />
                メンバー特典
              </p>
              <h2 id="member-benefits" className={panelTitle}>
                イベント参加・Discord招待
              </h2>
              <p className="text-body text-slate-700">
                入会後、コミュニティ限定イベントや資料、Discordでの交流に参加できます。
              </p>
            </div>
            <Link href="/join/form" className={`${btnSecondary} mt-auto sm:self-start`}>
              今すぐ仮入会
            </Link>
          </section>
        </div>
      </div>
    </main>
  );
}
