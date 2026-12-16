// 役割: 仮入会の区分選択 (/join/form)

import type { Metadata } from "next";
import Link from "next/link";
import { ShieldCheck } from "lucide-react";
import SiteShell from "@/components/site/SiteShell";
import { btnSecondary, textLink } from "@/components/site/siteStyles";
import EntryRow from "../_components/EntryRow";

export const metadata: Metadata = {
  title: "仮入会の区分選択 | Digitart サークル認証システム",
};

const ENTRIES = [
  {
    href: "/join/form/aoyama-student",
    audience: "在学中の方",
    title: "在学生",
    description: "青山学院大学に現在在学中の方向けです。\n学内メールで承認を行います。",
    action: "在学生として進む",
    primary: true,
  },
  {
    href: "/join/form/prospective-student",
    audience: "入学予定の方",
    title: "入学見込み",
    description: "青山学院大学への入学が決定されている方向けです。\nメール認証で仮入会できます（期限付き招待）。",
    action: "入学見込みとして進む",
  },
  {
    href: "/join/form/other",
    audience: "それ以外の方",
    title: "その他",
    description: "上記以外の方向けです。\n詳細をご確認のうえ、お問い合わせください。",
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

        <div className="grid items-start gap-6 lg:grid-cols-3">
          <ul className="min-w-0 divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white lg:col-span-2">
            {ENTRIES.map((entry) => (
              <EntryRow key={entry.href} {...entry} />
            ))}
          </ul>

          <aside className="flex min-w-0 flex-col rounded-lg border border-slate-200 bg-white" aria-label="ご案内">
            <section className="flex flex-col gap-2.5 border-b border-slate-200 p-6">
              <h2 className="flex items-center gap-2 text-sm font-bold">
                <ShieldCheck className="size-4 shrink-0 text-lime-800" aria-hidden="true" />
                このサイトについて
              </h2>
              <p className="text-sm leading-relaxed text-slate-700">
                ここは Digitart の会員認証システムです。正しいアドレスは <span className="font-mono font-medium">auth.digitart.jp</span> だけです。
              </p>
              <ul className="list-disc space-y-1 pl-4.5 text-sm leading-relaxed text-slate-700">
                <li>Discord や大学のパスワードを入力していただくことはありません</li>
                <li>入会費をこのサイトで支払うことはありません</li>
              </ul>
            </section>
            <section className="flex flex-col gap-2 p-6">
              <h2 className="text-sm font-bold">ご質問・ご連絡</h2>
              <p className="text-sm leading-relaxed text-slate-700">
                ご不明点やバグ報告は
                <Link href="/contact" className={`${textLink} mx-1 text-slate-900`}>
                  お問い合わせページ
                </Link>
                をご利用ください。
              </p>
              <p className="text-sm leading-relaxed text-slate-700">
                フォームが動作しない場合は
                <a href="mailto:aoyama.tech.exe@gmail.com" className={`${textLink} mx-1 break-all text-slate-900`}>
                  aoyama.tech.exe@gmail.com
                </a>
                までご連絡ください。
              </p>
            </section>
          </aside>
        </div>

        <Link href="/join" className={`${btnSecondary} sm:self-start`}>
          ← 入会・案内ページに戻る
        </Link>
      </main>
    </SiteShell>
  );
}
