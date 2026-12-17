// 役割: 入学予定者向け仮入会フォーム (/join/form/prospective-student)

import type { Metadata } from "next";
import Link from "next/link";
import { TriangleAlert } from "lucide-react";
import SrcCapture from "@/app/join/_components/SrcCapture";
import { ProvisionalStepLabel, ProvisionalStepProvider } from "@/app/join/form/_components/ProvisionalStep";
import { alertCaution, textLink } from "@/components/site/siteStyles";
import { isProspectiveFormOpen } from "@/lib/join";
import ProspectiveStudentForm from "./_components/ProspectiveStudentForm";

export const metadata: Metadata = {
  title: "仮入会フォーム（入学予定者向け） | Digitart サークル認証システム",
};

// 判定は isProspectiveFormOpen（lib/join.ts）で行う。期間を変えるときは両方を直す
const PERIOD = "2月1日 – 4月5日";

function PeriodNotice({ open }: { open: boolean }) {
  if (!open) {
    return (
      <div className={alertCaution}>
        <TriangleAlert className="mt-1 size-4 shrink-0" aria-hidden="true" />
        <p className="leading-relaxed">
          <strong>現在は受付期間外です。</strong>
          入学予定者の受付は毎年 <span className="font-mono">{PERIOD}</span> です。在学中の方は
          <Link href="/join/form/aoyama-student" className={`${textLink} mx-1 font-semibold`}>
            在学生の仮入会
          </Link>
          へお進みください。
        </p>
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-slate-200 bg-white p-4 text-sm text-slate-700">
      <span className="inline-flex items-center gap-1.5 rounded-sm border border-signal-line bg-signal-subtle px-2 py-0.5 text-xs font-semibold text-lime-800">
        <span className="size-2 shrink-0 bg-signal" aria-hidden="true" />
        受付中
      </span>
      <span>
        受付期間 <span className="font-mono text-heading">{PERIOD}</span>
      </span>
      <span>入学後は「在学生」の区分で申し込んでください。</span>
    </div>
  );
}

export default function ProspectiveStudentFormPage() {
  const open = isProspectiveFormOpen();

  return (
    <ProvisionalStepProvider>
      <SrcCapture />
      <main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
        <div className="flex flex-col gap-2.5">
          <ProvisionalStepLabel />
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-3xl leading-snug font-bold">仮入会フォーム</h1>
            <span className="rounded-sm border border-slate-400 bg-white px-2 py-0.5 text-xs font-semibold text-slate-700">
              入学予定者向け
            </span>
          </div>
          <p className="max-w-3xl text-body text-slate-700">
            学生番号が発行される前の方向けです。ふだん使っているメールアドレスに認証コードを送り、本人確認をします。
          </p>
        </div>

        <PeriodNotice open={open} />

        <div className="grid items-start gap-6 lg:grid-cols-3">
          <div className="min-w-0 lg:col-span-2">
            <ProspectiveStudentForm open={open} />
          </div>

          <aside
            className="flex min-w-0 flex-col divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white"
            aria-label="入学予定者の仮入会について"
          >
            <section className="flex flex-col gap-2.5 p-6">
              <h2 className="text-sm font-bold">入学後の手続き</h2>
              <p className="text-sm leading-relaxed text-slate-700">
                入学して学生番号が発行されたら、本入会のときに大学のメール（@aoyama.ac.jp）で改めて本人確認をします。
              </p>
            </section>
            <section className="flex flex-col gap-2.5 p-6">
              <h2 className="text-sm font-bold">使えるメールアドレス</h2>
              <p className="text-sm leading-relaxed text-slate-700">
                ふだん確認できる個人のアドレスを使ってください。高校のアドレスは卒業後に使えなくなることがあります。
              </p>
            </section>
            <section className="flex flex-col gap-2.5 p-6">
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
