// 役割: 留年・休学、退学・転出の届け出 (/year-end)。3 月の進級・卒業の確認の受付期間だけ使う

import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { getOwnYearEnd, type OwnYearEnd } from "@/actions/yearEnd";
import YearEndNoticeForm from "@/components/forms/YearEndNoticeForm";
import { alertError, alertNeutral, panel, panelTitle } from "@/components/site/siteStyles";
import { getSessionRole } from "@/lib/backendAuth";
import { hasMemberPrivilege } from "@/lib/permissions";

export const metadata: Metadata = {
  title: "進級しない方の届け出 | Digitart サークル認証システム",
};

const LOGIN = "/login?callbackUrl=%2Fyear-end";

function unavailableReason(own: OwnYearEnd): string | null {
  if (!own.is_member) return "この届け出の対象は会員です。OB/OG の方とサブアカウントは、届け出る必要はありません。";
  if (!own.is_open) return "今は届け出の受付期間ではありません。";
  return null;
}

export default async function YearEndPage() {
  const role = await getSessionRole().catch(() => null);
  if (!hasMemberPrivilege(role)) redirect(LOGIN);

  const own = await getOwnYearEnd();
  const unavailable = own && unavailableReason(own);

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
      <div className="flex flex-col gap-2.5">
        <h1 className="text-3xl leading-snug font-bold">進級しない方の届け出</h1>
        <p className="text-body text-slate-700">
          4 月に進級せず、留年・休学・退学・転出をする方は届け出てください。進級する方は、何もする必要はありません。
        </p>
      </div>
      {!own ? (
        <p role="alert" className={alertError}>
          届け出の状況を取得できませんでした。時間をおいて再度お試しください。
        </p>
      ) : unavailable ? (
        <p className={alertNeutral}>{unavailable}</p>
      ) : (
        <div className="grid items-start gap-6 lg:grid-cols-3">
          <section className={`${panel} flex flex-col gap-5.5 lg:col-span-2`} aria-labelledby="notice-title">
            <div className="flex flex-col gap-1.5">
              <h2 id="notice-title" className={panelTitle}>
                届け出の入力
              </h2>
              <p className="text-sm text-slate-700">締め切りは {own.closes_on} です。それまでは変更・取り消しができます。</p>
            </div>
            <YearEndNoticeForm initial={own} />
          </section>
        </div>
      )}
    </main>
  );
}
