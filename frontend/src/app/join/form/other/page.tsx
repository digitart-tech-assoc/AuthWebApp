// 役割: 対象外の方への案内 (/join/form/other)

import type { Metadata } from "next";
import Link from "next/link";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import { btnSecondary, textLink } from "@/components/site/siteStyles";

export const metadata: Metadata = {
  title: "入会対象外の方へ | Digitart サークル認証システム",
};

// 入会をお断りしたあとに「ここで終わり」にしないよう、入会以外の関わり方を並べる
const OTHER_WAYS = [
  {
    href: "/join/form/prospective-student",
    audience: "青山学院大学に入学予定の方",
    title: "入学見込みフォーム",
    description: "入学が決まっている方は、入学前から仮入会の手続きができます。",
    action: "入学見込みフォームへ",
    external: false,
  },
  {
    href: "/contact",
    audience: "どなたでも",
    title: "お問い合わせ",
    description: "活動内容やイベントについてのご質問、ご相談をお送りください。幹部会が回答します。",
    action: "問い合わせる",
    external: false,
  },
  {
    href: "https://www.digitart.jp",
    audience: "活動を知りたい方",
    title: "公式サイト",
    description: "活動内容や記事、イベントのお知らせを公開しています。",
    action: "公式サイトを見る",
    external: true,
  },
] as const;

export default function OtherApplicantFormPage() {
  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
      <div className="flex flex-col gap-2.5">
        <h1 className="text-3xl leading-snug font-bold">入会対象外の方へ</h1>
        <p className="max-w-3xl text-body text-slate-700">
          Digitart テクノロジー愛好会に興味を持ってくださり、ありがとうございます。申し訳ございませんが、当団体は現在、青山学院大学の学生のみ入会できます。
        </p>
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-3">
        <section className="flex min-w-0 flex-col gap-4 lg:col-span-2" aria-labelledby="other-ways">
          <div className="flex flex-col gap-1.5">
            <h2 id="other-ways" className="text-lg leading-normal font-bold">
              他の関わり方
            </h2>
            <p className="text-sm leading-relaxed text-slate-700">ご入会いただけない場合でも、次の方法で Digitart とつながれます。</p>
          </div>

          <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
            {OTHER_WAYS.map(({ href, audience, title, description, action, external }) => {
              const Icon = external ? ArrowUpRight : ArrowRight;
              const className = `${btnSecondary} shrink-0 sm:w-56`;
              const label = (
                <>
                  {action}
                  <Icon className="size-4 shrink-0" aria-hidden="true" />
                </>
              );
              return (
                <li key={href} className="flex flex-col gap-5 p-6 sm:flex-row sm:items-center sm:justify-between sm:p-7">
                  <div className="flex min-w-0 flex-col gap-2">
                    <p className="flex items-center gap-2 font-mono text-xs text-slate-600">
                      <span className="size-2 shrink-0 bg-slate-400" aria-hidden="true" />
                      {audience}
                    </p>
                    <h3 className="text-lg leading-normal font-bold">{title}</h3>
                    <p className="text-sm leading-relaxed text-slate-700">{description}</p>
                  </div>
                  {external ? (
                    <a href={href} className={className}>
                      {label}
                    </a>
                  ) : (
                    <Link href={href} className={className}>
                      {label}
                    </Link>
                  )}
                </li>
              );
            })}
          </ul>

          <div className="flex">
            <Link href="/join/form" className={`${btnSecondary} w-full sm:w-auto`}>
              区分選択に戻る
            </Link>
          </div>
        </section>

        <aside className="flex min-w-0 flex-col rounded-lg border border-slate-200 bg-white" aria-labelledby="other-eligibility">
          <section className="flex flex-col gap-2 border-b border-slate-200 p-6">
            <h2 id="other-eligibility" className="text-sm font-bold">
              入会対象について
            </h2>
            <p className="text-sm leading-relaxed text-slate-700">
              青山学院大学に所属する学生（入学予定の方を含む）が入会の対象です。他大学の学生や卒業生、社会人の方のご入会はお受けしていません。
            </p>
          </section>
          <section className="flex flex-col gap-2 p-6">
            <h3 className="text-sm font-bold">メールでのお問い合わせ</h3>
            <p className="text-sm leading-relaxed text-slate-700">フォームのほか、メールでも受け付けています。</p>
            <a href="mailto:aoyama.tech.exe@gmail.com" className={`${textLink} self-start text-sm break-all text-slate-900`}>
              aoyama.tech.exe@gmail.com
            </a>
          </section>
        </aside>
      </div>
    </main>
  );
}
