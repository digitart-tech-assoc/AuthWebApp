// 役割: 入会手続きの行き先を選ぶパネル（パネル全体がリンク）

import Link from "next/link";
import { ArrowRight } from "lucide-react";

interface EntryPanelProps {
  href: string;
  title: string;
  badge: string;
  description: string;
  /** パネル下部に出す、押した先でできること */
  action: string;
}

export default function EntryPanel({ href, title, badge, description, action }: EntryPanelProps) {
  return (
    <Link
      href={href}
      className="group flex h-full flex-col gap-3 rounded-lg border border-slate-200 bg-white p-6 transition-colors duration-150 hover:border-slate-900 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-signal"
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <h2 className="text-lg leading-normal font-bold">{title}</h2>
        <span className="rounded-sm border border-slate-400 px-1.5 text-xs font-semibold text-slate-700">{badge}</span>
      </div>
      <p className="text-sm leading-relaxed text-slate-700">{description}</p>
      <p className="mt-auto flex items-center gap-1.5 border-t border-slate-200 pt-4 text-sm font-semibold underline-offset-2 group-hover:underline">
        {action}
        <ArrowRight className="size-4 shrink-0" aria-hidden="true" />
      </p>
    </Link>
  );
}
