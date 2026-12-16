// 役割: メール認証の完了後に、Discord サーバーへの参加を案内する

"use client";

import { useState } from "react";
import { ArrowUpRight } from "lucide-react";
import DiscordMark from "@/components/site/DiscordMark";
import { btnDiscord, btnSecondary } from "@/components/site/siteStyles";

export default function InvitePanel({ inviteUrl }: { inviteUrl: string }) {
  const [copyStatus, setCopyStatus] = useState<string | null>(null);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(inviteUrl);
      setCopyStatus("コピーしました");
    } catch {
      setCopyStatus("コピーに失敗しました");
    }
    setTimeout(() => setCopyStatus(null), 2000);
  }

  return (
    <section className="rounded-lg border border-slate-200" aria-labelledby="invite-title">
      <div className="flex flex-col gap-5 p-5">
        <div className="flex items-center gap-4">
          <span className="flex size-12 shrink-0 items-center justify-center rounded-lg bg-[#5865F2] text-white">
            <DiscordMark className="size-7" />
          </span>
          <div className="flex min-w-0 flex-col gap-1">
            <h3 id="invite-title" className="text-base font-bold">
              最後に、Discord に参加しましょう
            </h3>
            <p className="text-sm leading-relaxed text-slate-700">下のボタンからサーバーに参加してください。</p>
          </div>
        </div>
        <a href={inviteUrl} target="_blank" rel="noreferrer" className={`${btnDiscord} w-full`}>
          Discord サーバーに参加する
          <ArrowUpRight className="size-4" aria-hidden="true" />
        </a>
      </div>

      <div className="flex flex-col gap-3 border-t border-slate-200 bg-slate-50 p-5">
        <p className="text-xs leading-relaxed text-slate-700">
          招待リンクは 1 回だけ使え、7 日間で期限が切れます。あとで参加する場合は、閉じる前にリンクをコピーしてください。
        </p>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="min-w-0 font-mono text-xs break-all text-slate-700">{inviteUrl}</span>
          <button type="button" onClick={() => void handleCopy()} className={btnSecondary}>
            <span aria-live="polite">{copyStatus ?? "リンクをコピー"}</span>
          </button>
        </div>
      </div>
    </section>
  );
}
