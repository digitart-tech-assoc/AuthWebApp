// 役割: 入会手続きの行き先を選ぶ一覧の 1 行（対象者・見出し・説明・ボタン）

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { btnPrimary, btnSecondary } from "@/components/site/siteStyles";

interface EntryRowProps {
  href: string;
  /** 見出しの上に出す対象者（例: 在学中の方） */
  audience: string;
  title: string;
  /** 改行（\n）はそのまま表示する */
  description: string;
  action: string;
  /** いちばん利用の多い行き先。主ボタンで表示する（一覧に 1 つだけ） */
  primary?: boolean;
}

export default function EntryRow({ href, audience, title, description, action, primary = false }: EntryRowProps) {
  return (
    <li className="flex flex-col gap-5 p-6 sm:flex-row sm:items-center sm:justify-between sm:p-7">
      <div className="flex min-w-0 flex-col gap-2">
        <p className="flex items-center gap-2 font-mono text-xs text-slate-600">
          <span className={`size-2 shrink-0 ${primary ? "bg-signal" : "bg-slate-400"}`} aria-hidden="true" />
          {audience}
        </p>
        <h2 className="text-lg leading-normal font-bold">{title}</h2>
        <p className="text-sm leading-relaxed whitespace-pre-line text-slate-700">{description}</p>
      </div>
      <Link href={href} className={`${primary ? btnPrimary : btnSecondary} shrink-0 sm:w-56`}>
        {action}
        <ArrowRight className="size-4 shrink-0" aria-hidden="true" />
      </Link>
    </li>
  );
}
