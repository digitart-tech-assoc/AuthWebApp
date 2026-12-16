"use client";

import Link from "next/link";
import { CircleCheck } from "lucide-react";
import { alertVerified, btnSecondary, formActions, panel, panelTitle } from "@/components/site/siteStyles";

interface FormStep5Props {
  studentNumber: string;
  name: string;
}

export default function FormStep5Complete({ studentNumber, name }: FormStep5Props) {
  return (
    <div className={`${panel} flex flex-col gap-5.5`}>
      <h2 className={panelTitle}>入会登録が完了しました</h2>

      <div role="status" className={alertVerified}>
        <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <p>{name} さん、本会員としての登録が完了しました。</p>
      </div>

      <section className="flex flex-col gap-2.5">
        <h3 className="text-sm font-bold">登録情報</h3>
        <dl className="divide-y divide-slate-200 rounded-md border border-slate-200 text-sm">
          <div className="flex min-h-11 items-center justify-between gap-4 px-4 py-2.5">
            <dt className="shrink-0 text-slate-700">学生番号</dt>
            <dd className="font-mono font-semibold">{studentNumber}</dd>
          </div>
          <div className="flex min-h-11 items-center justify-between gap-4 px-4 py-2.5">
            <dt className="shrink-0 text-slate-700">名前</dt>
            <dd className="min-w-0 font-semibold break-words">{name}</dd>
          </div>
        </dl>
      </section>

      <div className={formActions}>
        <Link href="/contact" className={btnSecondary}>
          お問い合わせ
        </Link>
      </div>
    </div>
  );
}
