"use client";

import { CircleAlert, CircleCheck, CircleX, TriangleAlert } from "lucide-react";
import { alertCaution, alertError, alertVerified, btnPrimary, formActions, panel, panelTitle, textLink } from "@/components/site/siteStyles";
import type { EligibilityCheckResult } from "@/types/join";

interface FormStep1Props {
  eligibility: EligibilityCheckResult;
  onContinue: () => void;
}

interface CheckRowProps {
  label: string;
  ok: boolean;
  okText: string;
  ngText: string;
}

function CheckRow({ label, ok, okText, ngText }: CheckRowProps) {
  const Icon = ok ? CircleCheck : CircleX;
  return (
    <div className="flex min-h-11 items-center justify-between gap-4 px-4 py-2.5">
      <dt className="font-semibold">{label}</dt>
      <dd className={`flex shrink-0 items-center gap-1.5 font-semibold ${ok ? "text-lime-800" : "text-red-700"}`}>
        <Icon className="size-4 shrink-0" aria-hidden="true" />
        {ok ? okText : ngText}
      </dd>
    </div>
  );
}

export default function FormStep1Eligibility({ eligibility, onContinue }: FormStep1Props) {
  const canContinue = eligibility.can_register;

  return (
    <div className={`${panel} flex flex-col gap-5.5`}>
      <h2 className={panelTitle}>入会資格確認</h2>

      <dl className="divide-y divide-slate-200 rounded-md border border-slate-200 text-sm">
        <CheckRow label="Discord ログイン" ok={eligibility.is_discord_linked} okText="確認済み" ngText="未リンク" />
        <CheckRow label="Pre-member 登録" ok={eligibility.is_pre_member} okText="登録済み" ngText="未登録" />
        <CheckRow label="支払済み確認" ok={eligibility.is_paid} okText="確認済み" ngText="未確認" />
      </dl>

      {eligibility.is_pre_member ? (
        <>
          <div className={canContinue ? alertVerified : alertError}>
            {canContinue ? (
              <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            ) : (
              <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            )}
            <p>{eligibility.reason}</p>
          </div>

          {canContinue && (
            <div className={formActions}>
              <button type="button" onClick={onContinue} className={`${btnPrimary} sm:ml-auto`}>
                続行 →
              </button>
            </div>
          )}
        </>
      ) : (
        <>
          <div className={alertCaution}>
            <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <p>現在、入会予定者リストに登録されていません。</p>
          </div>

          <ul className="list-disc space-y-2 pl-5 text-sm leading-relaxed text-slate-700">
            <li>
              初めてこのサークルに参加する方は、まず
              <a href="/join/form" className={`${textLink} mx-1 text-slate-900`}>仮入会フォーム</a>
              からお申込みください。
            </li>
            <li>
              本入会（こちらの本入会フォーム）は、<strong className="text-heading">入会費をお支払いのうえ</strong>ご入力いただく必要があります。
            </li>
            <li>
              すでに入会費をお支払い済みでこの表示が出る場合は、
              <a href="/contact" className={`${textLink} mr-1 text-slate-900`}>幹部会までお問い合わせ</a>
              ください。
            </li>
          </ul>
        </>
      )}
    </div>
  );
}
