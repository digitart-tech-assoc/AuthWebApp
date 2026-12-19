// 役割: 対象外の方への案内 (/join/form/other)

import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft, ArrowUpRight, Check } from "lucide-react";
import { btnPrimary, btnSecondary, textLink } from "@/components/site/siteStyles";

export const metadata: Metadata = {
  title: "入会の対象について | Digitart サークル認証システム",
};

const breadcrumbLink = `${textLink} inline-flex min-h-11 items-center`;

type OtherWayProps = {
  title: string;
  description: React.ReactNode;
  /** 行き先のリンク（ボタンの見た目） */
  children: React.ReactNode;
};

function OtherWay({ title, description, children }: OtherWayProps) {
  return (
    <li className="flex flex-col gap-4 p-6 sm:flex-row sm:items-center sm:justify-between sm:gap-6 sm:px-7">
      <div className="flex min-w-0 flex-col gap-1">
        <h3 className="text-lg leading-normal font-bold">{title}</h3>
        <p className="text-body text-slate-700">{description}</p>
      </div>
      {children}
    </li>
  );
}

export default function OtherApplicantFormPage() {
  return (
    <main className="mx-auto w-full max-w-6xl px-6 pt-8 pb-18">
      <div className="mx-auto flex max-w-4xl flex-col gap-8">
        <div className="flex flex-col gap-2">
          <nav aria-label="パンくずリスト">
            <ol className="flex flex-wrap items-center gap-x-3 text-sm text-slate-700">
              <li>
                <Link href="/join" className={breadcrumbLink}>
                  入会手続き
                </Link>
              </li>
              <li aria-hidden="true">/</li>
              <li>
                <Link href="/join/form" className={breadcrumbLink}>
                  仮入会
                </Link>
              </li>
              <li aria-hidden="true">/</li>
              <li aria-current="page">その他</li>
            </ol>
          </nav>
          <h1 className="text-3xl leading-snug font-bold">入会の対象について</h1>
          <p className="text-body text-slate-700">
            Digitart テクノロジー愛好会は青山学院大学の公認団体のため、入会できるのは青山学院大学の学生（在学生・入学予定者）に限られます。関心を持っていただき、ありがとうございます。
          </p>
        </div>

        <dl className="divide-y divide-slate-200 overflow-hidden rounded-lg border border-slate-200 bg-white text-sm leading-relaxed">
          <div className="flex flex-col sm:flex-row">
            <dt className="shrink-0 bg-slate-50 px-6 py-3 font-semibold text-slate-700 sm:w-40 sm:py-4">入会できる方</dt>
            <dd className="flex items-start gap-2 px-6 py-3 sm:py-4">
              <Check className="mt-1 size-4 shrink-0 text-lime-800" aria-hidden="true" />
              青山学院大学に在籍している方、入学が決まっている方
            </dd>
          </div>
          <div className="flex flex-col sm:flex-row">
            <dt className="shrink-0 bg-slate-50 px-6 py-3 font-semibold text-slate-700 sm:w-40 sm:py-4">入会できない方</dt>
            <dd className="px-6 py-3 text-slate-700 sm:py-4">他大学の学生、卒業生、社会人の方など</dd>
          </div>
        </dl>

        {/* 入会をお断りしたあとに行き止まりにしないよう、入会以外の関わり方を並べる */}
        <section className="flex flex-col gap-4" aria-labelledby="other-ways">
          <h2 id="other-ways" className="flex items-center gap-2.5 text-lg leading-normal font-bold">
            <span className="size-2 shrink-0 bg-signal" aria-hidden="true" />
            ほかの関わり方
          </h2>
          <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
            {/* 受付期間の判定は isProspectiveFormOpen（lib/join.ts）。期間を変えるときはここも直す */}
            <OtherWay
              title="青山学院大学に入学が決まっている"
              description="入学予定者として仮入会できます（受付は 2月1日 – 4月5日）。"
            >
              <Link href="/join/form/prospective-student" className={`${btnPrimary} shrink-0`}>
                入学予定者の仮入会へ
              </Link>
            </OtherWay>
            <OtherWay title="質問・相談がある" description="幹部会が窓口です。お問い合わせフォームへどうぞ。">
              <Link href="/contact" className={`${btnSecondary} shrink-0`}>
                お問い合わせ
              </Link>
            </OtherWay>
            <OtherWay title="活動の様子を見る" description="作品やイベントは公式サイトで紹介しています。">
              <a href="https://www.digitart.jp" className={`${btnSecondary} shrink-0`}>
                公式サイト
                <ArrowUpRight className="size-4 shrink-0" aria-hidden="true" />
              </a>
            </OtherWay>
          </ul>
        </section>

        <Link
          href="/join/form"
          className={`${textLink} inline-flex min-h-11 items-center gap-1 self-start text-sm font-semibold text-slate-900`}
        >
          <ArrowLeft className="size-4 shrink-0" aria-hidden="true" />
          区分選択に戻る
        </Link>
      </div>
    </main>
  );
}
