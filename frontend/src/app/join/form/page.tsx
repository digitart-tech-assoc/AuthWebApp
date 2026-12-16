// 役割: 仮入会の区分選択 (/join/form)

import type { Metadata } from "next";
import Link from "next/link";
import SiteShell from "@/components/site/SiteShell";
import { btnSecondary, textLink } from "@/components/site/siteStyles";
import EntryPanel from "../_components/EntryPanel";

export const metadata: Metadata = {
  title: "仮入会の区分選択 | Digitart サークル認証システム",
};

const ENTRIES = [
  {
    href: "/join/form/aoyama-student",
    title: "在学生",
    badge: "青山学院大学",
    description: "青山学院大学に現在在学中の方向けです。学内メールで承認を行います。",
    action: "フォームへ進む",
  },
  {
    href: "/join/form/prospective-student",
    title: "入学見込み",
    badge: "入学予定者",
    description: "青山学院大学への入学が決定されている方向けです。メール認証で仮入会できます（期限付き招待）。",
    action: "フォームへ進む",
  },
  {
    href: "/join/form/other",
    title: "その他",
    badge: "詳細確認",
    description: "上記以外の方向けです。詳細をご確認のうえ、お問い合わせください。",
    action: "詳細を確認する",
  },
] as const;

function modeLabel(mode: string | undefined): string | null {
  if (mode === "temporary") return "仮入会モードで表示しています（メール認証）";
  if (mode === "full") return "本入会モードで表示しています（詳細フォーム）";
  return null;
}

export default async function JoinFormSelectionPage({ searchParams }: { searchParams: Promise<{ mode?: string }> }) {
  const label = modeLabel((await searchParams).mode);

  // 配下の未刷新の画面に影響しないよう、layout ではなくこのページで共通の枠を表示する
  return (
    <SiteShell current="join">
      <main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
        <div className="flex flex-col items-start gap-2.5">
          <h1 className="text-3xl leading-snug font-bold">仮入会の区分選択</h1>
          <p className="text-body text-slate-700">当てはまる区分を選んでください。区分ごとに、仮入会の方法をご案内します。</p>
          {label && (
            <span className="rounded-sm border border-slate-400 bg-white px-2 py-0.5 text-xs font-semibold text-slate-700">{label}</span>
          )}
        </div>

        <ul className="grid gap-6 md:grid-cols-3">
          {ENTRIES.map((entry) => (
            <li key={entry.href}>
              <EntryPanel {...entry} />
            </li>
          ))}
        </ul>

        <section className="flex flex-col gap-2 rounded-lg border border-slate-200 bg-white p-6">
          <h2 className="text-sm font-bold">ご質問・ご連絡</h2>
          <p className="text-sm leading-relaxed text-slate-700">
            ご不明点やバグ報告がございましたら、
            <Link href="/contact" className={`${textLink} mx-1 text-slate-900`}>
              お問い合わせページ
            </Link>
            をご利用ください。
          </p>
          <p className="text-sm leading-relaxed break-words text-slate-700">
            お問い合わせフォームが動作しない場合は、aoyama.tech.exe@gmail.com までご連絡ください。
          </p>
        </section>

        <Link href="/join" className={`${btnSecondary} sm:self-start`}>
          ← 入会・案内ページに戻る
        </Link>
      </main>
    </SiteShell>
  );
}
