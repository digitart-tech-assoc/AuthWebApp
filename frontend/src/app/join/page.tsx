// 役割: 入会案内トップ (/join)

import type { Metadata } from "next";
import { ShieldCheck } from "lucide-react";
import SiteShell from "@/components/site/SiteShell";
import EntryRow from "./_components/EntryRow";
import SrcCapture from "./_components/SrcCapture";

export const metadata: Metadata = {
  title: "入会手続き | Digitart サークル認証システム",
};

const FLOW = [
  { title: "仮入会", description: "メール認証で仮登録" },
  { title: "入会費の支払い", description: "幹部会が支払いを確認" },
  { title: "本入会", description: "Discord ログインと詳細フォーム" },
  { title: "会員ロール付与", description: "Discord に自動で反映" },
] as const;

const ENTRIES = [
  {
    href: "/join/form?mode=temporary",
    audience: "はじめての方",
    title: "仮入会（メール認証）",
    description: "青山学院大学の在学生・入学予定の方が対象です。大学メールまたは個人メールで本人確認をします。",
    action: "仮入会をはじめる",
    primary: true,
  },
  {
    href: "/join/member",
    audience: "入会費を支払った方",
    title: "本入会（詳細フォーム）",
    description:
      "仮入会と入会費の支払いが済んでいる方が対象です。Discord アカウント、学生番号、青山学院のメールアドレスを用意してください。",
    action: "本入会へ進む",
  },
  {
    href: "/contact",
    audience: "どなたでも",
    title: "お問い合わせ",
    description: "入会の条件や手続きで分からないことがあれば、幹部会が回答します。",
    action: "問い合わせる",
  },
] as const;

export default function JoinGuidePage() {
  // 配下の画面の layout と共通の枠が二重にならないよう、layout ではなくこのページで表示する
  return (
    <SiteShell current="join">
      <SrcCapture />
      <main className="mx-auto flex w-full max-w-6xl flex-col gap-8 px-6 pt-12 pb-18">
        <div className="flex flex-col gap-2.5">
          <h1 className="text-3xl leading-snug font-bold">入会手続き</h1>
          <p className="max-w-3xl text-body text-slate-700">
            Digitart テクノロジー愛好会への入会は、次の順番で進みます。いまどの段階にいるかを確かめてから、該当する手続きを選んでください。
          </p>
        </div>

        {/* 項目の間の線は、背景色を 1px のすき間から見せて引く */}
        <ol
          aria-label="入会までの流れ"
          className="grid gap-px overflow-hidden rounded-lg border border-slate-200 bg-slate-200 sm:grid-cols-2 lg:grid-cols-4"
        >
          {FLOW.map(({ title, description }, index) => (
            <li key={title} className="flex flex-col gap-1.5 bg-white px-6 py-5">
              <span className="font-mono text-xs text-slate-600" aria-hidden="true">
                {String(index + 1).padStart(2, "0")}
              </span>
              <span className="text-body font-bold">{title}</span>
              <span className="text-sm leading-relaxed text-slate-600">{description}</span>
            </li>
          ))}
        </ol>

        <div className="grid items-start gap-6 lg:grid-cols-3">
          <ul className="min-w-0 divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white lg:col-span-2">
            {ENTRIES.map((entry) => (
              <EntryRow key={entry.href} {...entry} />
            ))}
          </ul>

          <aside className="flex min-w-0 flex-col gap-3 rounded-lg border border-slate-200 bg-white p-6" aria-labelledby="about-site">
            <h2 id="about-site" className="flex items-center gap-2 text-sm font-bold">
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
          </aside>
        </div>
      </main>
    </SiteShell>
  );
}
