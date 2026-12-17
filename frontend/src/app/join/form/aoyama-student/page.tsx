// 役割: 在学生向け仮入会フォーム (/join/form/aoyama-student)

import type { Metadata } from "next";
import Link from "next/link";
import SrcCapture from "@/app/join/_components/SrcCapture";
import { ProvisionalStepLabel, ProvisionalStepProvider } from "@/app/join/form/_components/ProvisionalStep";
import { textLink } from "@/components/site/siteStyles";
import AoyamaStudentForm from "./_components/AoyamaStudentForm";

export const metadata: Metadata = {
  title: "仮入会フォーム（在学生向け） | Digitart サークル認証システム",
};

const FLOW = [
  "必要事項（氏名、学生番号）を入力して「次へ」を押してください。",
  "任意のアンケート（4問）に答えて、認証コードを送信します。答えずに進むこともできます。",
  "入力した学生番号のメールアドレス宛に、認証コード（6桁）が届きます。",
  "メールに届いた認証コードを、このページの確認欄に入力してください。",
  "認証に成功すると、Discord 招待リンクが発行されます。リンクからサーバーに参加してください。",
] as const;

export default function AoyamaStudentFormPage() {
  return (
    <ProvisionalStepProvider>
      <SrcCapture />
      <main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
        <div className="flex flex-col gap-2.5">
          <ProvisionalStepLabel />
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-3xl leading-snug font-bold">仮入会フォーム</h1>
            <span className="rounded-sm border border-slate-400 bg-white px-2 py-0.5 text-xs font-semibold text-slate-700">
              在学生向け
            </span>
          </div>
          <p className="text-body text-slate-700">青山学院大学に在学中の方の仮入会フォームです。大学のメールアドレスで本人確認を行います。</p>
        </div>

        <div className="grid items-start gap-6 lg:grid-cols-3">
          <div className="min-w-0 lg:col-span-2">
            <AoyamaStudentForm />
          </div>

          <aside className="flex flex-col rounded-lg border border-slate-200 bg-white" aria-label="仮入会について">
            <section className="flex flex-col gap-2.5 border-b border-slate-200 p-6">
              <h2 className="text-sm font-bold">入会の流れ</h2>
              <ol className="list-decimal space-y-2 pl-6 text-sm leading-relaxed text-slate-700 marker:font-mono marker:text-slate-600">
                {FLOW.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
            </section>
            <section className="flex flex-col gap-2 p-6">
              <h2 className="text-sm font-bold">ご質問・ご連絡</h2>
              <p className="text-sm leading-relaxed text-slate-700">
                <Link href="/contact" className={`${textLink} mr-1 text-slate-900`}>
                  お問い合わせフォーム
                </Link>
                からお送りください。
              </p>
            </section>
          </aside>
        </div>
      </main>
    </ProvisionalStepProvider>
  );
}
