// 役割: 仮入会の区分選択 (/join/form)

import type { Metadata } from "next";
import Link from "next/link";
import SiteShell from "@/components/site/SiteShell";
import { textLink } from "@/components/site/siteStyles";
import CategorySelect from "./_components/CategorySelect";

export const metadata: Metadata = {
  title: "仮入会の区分選択 | Digitart サークル認証システム",
};

const yearMonth = new Intl.DateTimeFormat("ja-JP", { timeZone: "Asia/Tokyo", year: "numeric", month: "long" });

export default function JoinFormSelectionPage() {
  // 配下の未刷新の画面に影響しないよう、layout ではなくこのページで共通の枠を表示する
  return (
    <SiteShell current="join">
      <main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
        <div className="flex flex-col gap-2.5">
          <p className="flex items-center gap-2 font-mono text-xs font-medium text-slate-600">
            <span className="size-2 shrink-0 bg-signal" aria-hidden="true" />
            仮入会 · 区分の選択
          </p>
          <h1 className="text-3xl leading-snug font-bold">あなたに当てはまる区分を選んでください</h1>
          <p className="max-w-3xl text-body text-slate-700">
            区分によって、本人確認に使うメールアドレスが変わります。迷ったときは、いまの在籍状況（{yearMonth.format(new Date())}時点）で選んでください。
          </p>
        </div>

        <div className="grid items-start gap-6 lg:grid-cols-3">
          <div className="min-w-0 lg:col-span-2">
            <CategorySelect />
          </div>

          <aside className="flex min-w-0 flex-col rounded-lg border border-slate-200 bg-white" aria-label="仮入会について">
            <section className="flex flex-col gap-3 border-b border-slate-200 p-6">
              <h2 className="text-sm font-bold">仮入会でできること</h2>
              <ul className="list-disc space-y-1 pl-4.5 text-sm leading-relaxed text-slate-700">
                <li>Discord サーバーに参加し、活動の様子を見られます</li>
                <li>入会費の支払い前でも、体験として活動に参加できます</li>
              </ul>
            </section>
            <section className="flex flex-col gap-2.5 p-6">
              <h2 className="text-sm font-bold">区分が分からないとき</h2>
              <p className="text-sm leading-relaxed text-slate-700">
                編入・休学中・科目等履修生などで迷う場合は、
                <Link href="/contact" className={`${textLink} mr-1 text-slate-900`}>
                  お問い合わせ
                </Link>
                から幹部会に確認してください。
              </p>
            </section>
          </aside>
        </div>
      </main>
    </SiteShell>
  );
}
