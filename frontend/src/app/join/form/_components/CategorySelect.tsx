"use client";

// 役割: 仮入会の区分をラジオボタンで選び、選んだ区分のページへ進む

import { useState } from "react";
import Link from "next/link";
import { ArrowRight, Info, Mail } from "lucide-react";
import { btnPrimary, btnSecondary } from "@/components/site/siteStyles";

const CATEGORIES = [
  {
    href: "/join/form/aoyama-student",
    title: "在学生",
    tag: "青山学院大学",
    who: "青山学院大学の学部・短期大学・大学院に在籍している方",
    Icon: Mail,
    how: "大学のメール（@aoyama.ac.jp）で本人確認",
    action: "在学生として仮入会する",
  },
  {
    href: "/join/form/prospective-student",
    title: "入学予定",
    tag: "入学決定済み",
    who: "青山学院大学への入学が決まっていて、まだ学生番号がない方",
    Icon: Mail,
    how: "個人のメールアドレスで本人確認（受付期間あり）",
    action: "入学予定者として仮入会する",
  },
  {
    href: "/join/form/other",
    title: "その他",
    tag: "上記以外",
    who: "他大学の学生、卒業生、社会人の方など",
    Icon: Info,
    how: "入会の条件と、ほかの関わり方をご案内します",
    action: "案内を見る",
  },
] as const;

export default function CategorySelect() {
  const [selected, setSelected] = useState<(typeof CATEGORIES)[number]>(CATEGORIES[0]);

  return (
    <div className="flex min-w-0 flex-col gap-5">
      <fieldset className="min-w-0 divide-y divide-slate-200 overflow-hidden rounded-lg border border-slate-200 bg-white">
        <legend className="sr-only">仮入会の区分</legend>
        {CATEGORIES.map((category, index) => {
          const { href, title, tag, who, Icon, how } = category;
          const checked = category === selected;
          const id = `category-${index}`;
          return (
            <label
              key={href}
              className={`relative flex cursor-pointer items-start gap-4 px-6 py-6 transition-colors duration-150 hover:bg-slate-50 sm:px-7 ${checked ? "bg-slate-50" : ""}`}
            >
              {checked && <span className="absolute inset-y-0 left-0 w-0.75 bg-signal" aria-hidden="true" />}
              <input
                type="radio"
                name="category"
                className="mt-1 size-5 shrink-0 cursor-pointer accent-slate-900 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-signal"
                checked={checked}
                onChange={() => setSelected(category)}
                aria-labelledby={`${id}-title`}
                aria-describedby={`${id}-detail`}
              />
              <span className="flex min-w-0 flex-col gap-2">
                <span id={`${id}-title`} className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                  <span className="text-lg leading-normal font-bold">{title}</span>
                  <span className="rounded-sm border border-slate-300 px-2 py-0.5 font-mono text-xs font-medium text-slate-700">{tag}</span>
                </span>
                <span id={`${id}-detail`} className="flex flex-col gap-2 text-sm leading-relaxed">
                  <span className="text-slate-700">{who}</span>
                  <span className="flex items-start gap-2 text-slate-600">
                    <Icon className="mt-1 size-3.5 shrink-0" aria-hidden="true" />
                    {how}
                  </span>
                </span>
              </span>
            </label>
          );
        })}
      </fieldset>

      <div className="flex flex-col-reverse justify-between gap-3 sm:flex-row">
        <Link href="/join" className={btnSecondary}>
          入会手続きに戻る
        </Link>
        <Link href={selected.href} className={btnPrimary}>
          {selected.action}
          <ArrowRight className="size-4 shrink-0" aria-hidden="true" />
        </Link>
      </div>
    </div>
  );
}
