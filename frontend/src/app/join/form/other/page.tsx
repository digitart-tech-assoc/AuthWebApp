// 役割: 対象外の方への案内 (/join/form/other)

import type { Metadata } from "next";
import Link from "next/link";
import { btnSecondary, panel, panelTitle, textLink } from "@/components/site/siteStyles";

export const metadata: Metadata = {
  title: "入会対象外の方へのご案内 | Digitart サークル認証システム",
};

export default function OtherApplicantFormPage() {
  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
      <div className="flex flex-col gap-2.5">
        <h1 className="text-3xl leading-snug font-bold">入会対象外の方へのご案内</h1>
        <p className="max-w-3xl text-body text-slate-700">
          Digitart テクノロジー愛好会に興味を持ってくださり、ありがとうございます。申し訳ございませんが、当団体は現在、青山学院大学の学生のみ入会できます。
        </p>
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-3">
        <div className={`${panel} flex flex-col gap-5.5 lg:col-span-2`}>
          <section className="flex flex-col gap-2">
            <h2 className={panelTitle}>入会対象について</h2>
            <p className="text-body text-slate-700">
              Digitart テクノロジー愛好会は、青山学院大学に所属する学生のみ入会対象としています。他大学の学生や卒業生の方、また社会人の方のご入会はお受けしていません。
            </p>
          </section>
          <section className="flex flex-col gap-2 border-t border-slate-200 pt-5.5">
            <h2 className={panelTitle}>以下の場合にお力になれるかもしれません</h2>
            <ul className="list-disc space-y-1 pl-5 text-body text-slate-700">
              <li>
                青山学院大学への入学が決定している場合：
                <Link href="/join/form/prospective-student" className={`${textLink} mr-1 text-slate-900`}>
                  入学見込みフォーム
                </Link>
                からお申し込みください
              </li>
              <li>ご質問やその他のご相談がある場合：「ご質問やご相談」の連絡先までご連絡ください</li>
            </ul>
          </section>
          <div className="flex border-t border-slate-200 pt-5.5">
            <Link href="/join/form" className={`${btnSecondary} w-full sm:w-auto`}>
              ← フォーム選択に戻る
            </Link>
          </div>
        </div>

        <aside className="flex min-w-0 flex-col rounded-lg border border-slate-200 bg-white" aria-labelledby="other-contact">
          <section className="flex flex-col gap-2 border-b border-slate-200 p-6">
            <h2 id="other-contact" className="text-sm font-bold">
              ご質問やご相談
            </h2>
            <p className="text-sm leading-relaxed text-slate-700">
              ご不明な点やご質問がございましたら、以下のどちらかからお気軽にお問い合わせください。
            </p>
          </section>
          <section className="flex flex-col gap-2 border-b border-slate-200 p-6">
            <h3 className="text-sm font-bold">お問い合わせフォーム</h3>
            <p className="text-sm leading-relaxed text-slate-700">
              <Link href="/contact" className={`${textLink} mr-1 text-slate-900`}>
                Web フォーム
              </Link>
              からご質問をお送りいただけます。
            </p>
          </section>
          <section className="flex flex-col gap-2 p-6">
            <h3 className="text-sm font-bold">メール</h3>
            <p className="text-sm leading-relaxed text-slate-700">
              <a href="mailto:aoyama.tech.exe@gmail.com" className={`${textLink} break-all text-slate-900`}>
                aoyama.tech.exe@gmail.com
              </a>
            </p>
          </section>
        </aside>
      </div>
    </main>
  );
}
