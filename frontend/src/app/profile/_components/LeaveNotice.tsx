// 役割: プロフィール画面の、退学・転出の届け出（いつでも出せる。#357）

import type { OwnYearEnd } from "@/actions/yearEnd";
import YearEndNoticeForm from "@/components/forms/YearEndNoticeForm";
import { panel, panelTitle } from "@/components/site/siteStyles";

export default function LeaveNotice({ initial }: { initial: OwnYearEnd }) {
  return (
    <section className={`${panel} flex flex-col gap-5.5`} aria-labelledby="leave-notice-title">
      <div className="flex flex-col gap-1.5">
        <h2 id="leave-notice-title" className={panelTitle}>
          退学・転出の届け出
        </h2>
        <p className="text-sm leading-relaxed text-slate-700">
          本学に在籍しなくなる方は届け出てください。運営が確認してから、ロールを変更します。
        </p>
      </div>
      <YearEndNoticeForm initial={initial} leaveOnly />
    </section>
  );
}
